using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.Diagnostics;
using System.Net;
using System.Runtime.InteropServices;

namespace SplitFlow;

// Kill only this instance's SSH and sing-box children if the tray process terminates.
internal sealed class ChildJob : IDisposable
{
    [StructLayout(LayoutKind.Sequential)]
    private struct BasicLimits
    {
        public long ProcessTime, JobTime;
        public uint Flags;
        public nuint MinWorkingSet, MaxWorkingSet;
        public uint ActiveProcesses;
        public nuint Affinity;
        public uint Priority, Scheduling;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct Limits
    {
        public BasicLimits Basic;
        public ulong Read, Write, Other, ReadBytes, WriteBytes, OtherBytes;
        public nuint ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeFileHandle CreateJobObjectW(IntPtr attributes, IntPtr name);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(SafeFileHandle job, int info, ref Limits data, int size);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(SafeFileHandle job, SafeProcessHandle process);
    private readonly SafeFileHandle handle = CreateJobObjectW(IntPtr.Zero, IntPtr.Zero);
    internal ChildJob()
    {
        var limits = new Limits { Basic = new BasicLimits { Flags = 0x2000 /* KILL_ON_JOB_CLOSE */ } };
        if (handle.IsInvalid || !SetInformationJobObject(handle, 9, ref limits, Marshal.SizeOf<Limits>()))
            throw new Win32Exception();
    }
    internal void Add(Process process)
    {
        if (!AssignProcessToJobObject(handle, process.SafeHandle)) throw new Win32Exception();
    }
    public void Dispose() => handle.Dispose();

    [DllImport("iphlpapi.dll")]
    private static extern uint GetExtendedTcpTable(byte[]? table, ref int size, bool order, int family, int type, int reserved);
    internal static bool OwnsLoopback(int pid, int port)
    {
        // AF_INET / TCP_TABLE_OWNER_PID_LISTENER. Each MIB_TCPROW_OWNER_PID has six DWORDs.
        int size = 0;
        if (GetExtendedTcpTable(null, ref size, false, 2, 3, 0) != 122) return false;
        byte[] rows = new byte[size];
        if (GetExtendedTcpTable(rows, ref size, false, 2, 3, 0) != 0) return false;
        for (int i = 0, offset = 4; i < BitConverter.ToInt32(rows, 0); i++, offset += 24)
        {
            if (BitConverter.ToInt32(rows, offset + 20) == pid &&
                BitConverter.ToUInt32(rows, offset + 4) == 0x0100007f &&
                IPAddress.NetworkToHostOrder(BitConverter.ToInt16(rows, offset + 8)) == port) return true;
        }
        return false;
    }
}
