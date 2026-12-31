// Host the x86 Python runtime supplied by BLE SW Update 1.3.8.
// The Python 3 launcher builds this into its private temporary directory.
using System;
using System.IO;
using System.Runtime.InteropServices;

internal static class BleReader {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr LoadLibrary(string path);
    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, ExactSpelling = true)]
    static extern IntPtr GetProcAddress(IntPtr module, string name);
    [DllImport("python27.dll", CallingConvention = CallingConvention.Cdecl)]
    static extern void Py_InitializeEx(int signals);
    [DllImport("python27.dll", CallingConvention = CallingConvention.Cdecl)]
    static extern void PyEval_InitThreads();
    [DllImport("python27.dll", CallingConvention = CallingConvention.Cdecl)]
    static extern int PyRun_SimpleStringFlags(string code, IntPtr flags);
    [DllImport("python27.dll", CallingConvention = CallingConvention.Cdecl)]
    static extern void Py_Finalize();

    static int Main(string[] args) {
        if (args.Length != 1 || IntPtr.Size != 4) return 2;
        var python = LoadLibrary(Path.GetFullPath("python27.dll"));
        if (python == IntPtr.Zero) throw new DllNotFoundException("Bluegiga python27.dll");
        // Frozen updater modules require -S -B -O.
        foreach (string name in new[] {"Py_NoSiteFlag", "Py_DontWriteBytecodeFlag", "Py_OptimizeFlag"}) {
            var flag = GetProcAddress(python, name);
            if (flag == IntPtr.Zero) throw new MissingFieldException(name);
            Marshal.WriteInt32(flag, 1);
        }
        Py_InitializeEx(0);
        try {
            PyEval_InitThreads();
            return PyRun_SimpleStringFlags(args[0], IntPtr.Zero);
        } finally {
            Py_Finalize();
        }
    }
}
