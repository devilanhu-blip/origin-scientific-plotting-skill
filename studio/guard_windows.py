"""Read-only Windows process observation for the single-use Studio worker."""


def _check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def file_version(program):
    """Read the registered server's fixed file version before COM activation."""
    import ctypes as c
    from ctypes import wintypes as w

    api = c.WinDLL("version", winmode=0x800, use_last_error=True)
    size = api.GetFileVersionInfoSizeW
    size.argtypes, size.restype = (w.LPCWSTR, c.POINTER(w.DWORD)), w.DWORD
    load = api.GetFileVersionInfoW
    load.argtypes, load.restype = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID), w.BOOL
    query = api.VerQueryValueW
    query.argtypes = (w.LPVOID, w.LPCWSTR, c.POINTER(w.LPVOID), c.POINTER(w.UINT))
    query.restype = w.BOOL
    n = size(str(program), None)
    _check(n > 0, "Cannot inspect the Origin executable")
    data = c.create_string_buffer(n)
    _check(load(str(program), 0, n, data), "Missing Origin version information")
    ptr, length = w.LPVOID(), w.UINT()
    _check(
        query(data, "\\", c.byref(ptr), c.byref(length)) and ptr.value and length.value >= 16,
        "Cannot verify Origin file version",
    )
    info = c.cast(ptr, c.POINTER(w.DWORD))
    _check(info[0] == 0xFEEF04BD, "Unexpected file version format")
    return (info[2] >> 16, info[2] & 65535, info[3] >> 16, info[3] & 65535)


def _same_process(row, observed):
    return all(
        type(observed.get(key)) is int and observed[key] == row[key]
        for key in ("pid", "creation_filetime")
    )


class _ProcessTable:
    """Read-only Windows process handles. Keep the proven handle until after the exit check."""

    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w

        class Entry(c.Structure):
            _fields_ = [
                ("dwSize", w.DWORD),
                ("cntUsage", w.DWORD),
                ("pid", w.DWORD),
                ("heap", c.c_size_t),
                ("module", w.DWORD),
                ("threads", w.DWORD),
                ("parent", w.DWORD),
                ("priority", w.LONG),
                ("flags", w.DWORD),
                ("name", w.WCHAR * 260),
            ]

        k = c.WinDLL("kernel32", winmode=0x800, use_last_error=True)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        self.c, self.w, self.Entry = c, w, Entry

        def bind(name, arguments, result):
            fn = getattr(k, name)
            fn.argtypes, fn.restype = arguments, result
            return fn

        self.take = bind("CreateToolhelp32Snapshot", [w.DWORD, w.DWORD], w.HANDLE)
        self.first = bind("Process32FirstW", [w.HANDLE, c.POINTER(Entry)], w.BOOL)
        self.next = bind("Process32NextW", [w.HANDLE, c.POINTER(Entry)], w.BOOL)
        self.open = bind("OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE)
        self.query = bind(
            "QueryFullProcessImageNameW", [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)], w.BOOL
        )
        self.times = bind("GetProcessTimes", [w.HANDLE] + [c.POINTER(w.FILETIME)] * 4, w.BOOL)
        self.system_time = bind("GetSystemTimeAsFileTime", [c.POINTER(w.FILETIME)], None)
        self.wait = bind("WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD)
        self.release = bind("CloseHandle", [w.HANDLE], w.BOOL)

    @staticmethod
    def _ticks(value):
        return (value.dwHighDateTime << 32) | value.dwLowDateTime

    def clock(self):
        now = self.w.FILETIME()
        self.system_time(self.c.byref(now))
        return self._ticks(now)

    def _handle(self, pid):
        # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE. No terminate/write rights.
        handle = self.open(0x1000 | 0x00100000, False, pid)
        if not handle:
            raise self.c.WinError(self.c.get_last_error())
        return handle

    def _identity(self, handle, pid):
        c, w = self.c, self.w
        size = w.DWORD(32768)
        image = c.create_unicode_buffer(size.value)
        if not self.query(handle, 0, image, c.byref(size)):
            raise c.WinError(c.get_last_error())
        values = [w.FILETIME() for _ in range(4)]
        if not self.times(handle, *(c.byref(value) for value in values)):
            raise c.WinError(c.get_last_error())
        return dict(pid=pid, creation_filetime=self._ticks(values[0]), executable_path=image.value)

    def snapshot(self):
        c = self.c
        handle = self.take(2, 0)  # TH32CS_SNAPPROCESS includes names of inaccessible processes.
        if handle == c.c_void_p(-1).value:
            raise c.WinError(c.get_last_error())
        rows = []
        try:
            entry = self.Entry()
            entry.dwSize = c.sizeof(entry)
            found = self.first(handle, c.byref(entry))
            while found:
                if entry.name.lower() in {"origin64.exe", "origin.exe"}:
                    try:
                        target = self._handle(entry.pid)
                        try:
                            row = self._identity(target, entry.pid)
                        finally:
                            self.release(target)
                    except OSError as exc:
                        row = dict(pid=entry.pid, name=entry.name, identity_error=str(exc))
                    rows.append(row)
                found = self.next(handle, c.byref(entry))
            if c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                raise c.WinError(c.get_last_error())
            return sorted(rows, key=lambda row: row["pid"])
        finally:
            self.release(handle)

    def pin(self, row, verify_image):
        handle = self._handle(row["pid"])
        try:
            observed = self._identity(handle, row["pid"])
            _check(_same_process(row, observed), "Process identity changed while pinning")
            verify_image(observed)
            _check(not self.exited(handle, 0), "Process already exited")
            return handle
        except BaseException:
            self.release(handle)
            raise

    def exited(self, handle, milliseconds):
        result = self.wait(handle, milliseconds)
        if result not in (0, 258):  # WAIT_OBJECT_0, WAIT_TIMEOUT
            raise self.c.WinError(self.c.get_last_error())
        return result == 0
