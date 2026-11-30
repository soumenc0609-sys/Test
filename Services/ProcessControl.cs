using System.Diagnostics;
using System.Runtime.InteropServices;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Pause / continue a running tool and everything it started (e.g. the 2D renderer's worker processes):
/// Windows freezes the processes, so they use no processor or graphics card until they continue.
/// </summary>
public static class ProcessControl
{
    [DllImport("ntdll.dll")] private static extern int NtSuspendProcess(IntPtr handle);
    [DllImport("ntdll.dll")] private static extern int NtResumeProcess(IntPtr handle);

    [DllImport("kernel32.dll", SetLastError = true)] private static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)] private static extern bool Process32FirstW(IntPtr snap, ref PROCESSENTRY32W e);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)] private static extern bool Process32NextW(IntPtr snap, ref PROCESSENTRY32W e);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr h);

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct PROCESSENTRY32W
    {
        public uint dwSize, cntUsage, th32ProcessID;
        public IntPtr th32DefaultHeapID;
        public uint th32ModuleID, cntThreads, th32ParentProcessID;
        public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string szExeFile;
    }

    public static void SuspendTree(Process p) => ForTree(p, h => NtSuspendProcess(h));
    public static void ResumeTree(Process p) => ForTree(p, h => NtResumeProcess(h));

    private static void ForTree(Process root, Func<IntPtr, int> act)
    {
        if (!OperatingSystem.IsWindows()) return;
        int rootId;
        try
        {
            if (root.HasExited) return;
            rootId = root.Id;
        }
        catch (InvalidOperationException)
        {
            return;
        }
        foreach (var id in Tree(rootId))
        {
            try
            {
                using var p = id == rootId ? null : Process.GetProcessById(id);
                act((p ?? root).Handle);
            }
            catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception)
            {
                /* the process just ended */
            }
        }
    }

    /// <summary>the process and all its children, grandchildren …</summary>
    private static List<int> Tree(int rootId)
    {
        var parentOf = new List<(int Id, int Parent)>();
        var snap = CreateToolhelp32Snapshot(0x2 /* TH32CS_SNAPPROCESS */, 0);
        if (snap != IntPtr.Zero && snap != new IntPtr(-1))
        {
            try
            {
                var e = new PROCESSENTRY32W { dwSize = (uint)Marshal.SizeOf<PROCESSENTRY32W>() };
                if (Process32FirstW(snap, ref e))
                    do parentOf.Add(((int)e.th32ProcessID, (int)e.th32ParentProcessID));
                    while (Process32NextW(snap, ref e));
            }
            finally
            {
                CloseHandle(snap);
            }
        }
        var result = new List<int> { rootId };
        for (int i = 0; i < result.Count; i++)
            foreach (var (id, parent) in parentOf)
                if (parent == result[i] && id != parent && !result.Contains(id)) result.Add(id);
        return result;
    }
}
