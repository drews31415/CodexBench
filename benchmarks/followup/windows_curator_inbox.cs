using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public static class AahUnattendedInbox
{
    [StructLayout(LayoutKind.Sequential)]
    private struct FileInformation
    {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
        public uint Volume, HighSize, LowSize, Links, IndexHigh, IndexLow;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFileW(string path, uint access, uint share, IntPtr security,
        uint disposition, uint flags, IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileInformation information);

    public static byte[] Read(string path)
    {
        const uint GenericRead = 0x80000000;
        const uint ShareRead = 1;
        const uint OpenExisting = 3;
        const uint OpenReparsePoint = 0x00200000;
        const uint DirectoryOrReparsePoint = 0x410;
        using (SafeFileHandle handle = CreateFileW(path, GenericRead, ShareRead, IntPtr.Zero,
            OpenExisting, OpenReparsePoint, IntPtr.Zero))
        {
            if (handle.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
            FileInformation information;
            if (!GetFileInformationByHandle(handle, out information)) throw new Win32Exception(Marshal.GetLastWin32Error());
            if ((information.Attributes & DirectoryOrReparsePoint) != 0 || information.Links != 1 ||
                information.HighSize != 0 || information.LowSize < 1 || information.LowSize > 196608)
                throw new IOException("Unexpected inbox file.");
            byte[] bytes = new byte[information.LowSize];
            using (FileStream stream = new FileStream(handle, FileAccess.Read))
            {
                int offset = 0;
                while (offset < bytes.Length)
                {
                    int count = stream.Read(bytes, offset, bytes.Length - offset);
                    if (count == 0) throw new IOException("Incomplete inbox file.");
                    offset += count;
                }
            }
            return bytes;
        }
    }
}
