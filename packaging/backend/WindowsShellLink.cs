// Unicode Windows Shell shortcut access for disposable installer acceptance.
// IShellLinkW avoids WScript.Shell.TargetPath's legacy ANSI conversion.
// https://learn.microsoft.com/windows/win32/api/shobjidl_core/nn-shobjidl_core-ishelllinkw
// https://learn.microsoft.com/windows/win32/api/shobjidl_core/nf-shobjidl_core-ishelllinkw-getpath
// https://learn.microsoft.com/windows/win32/api/objidl/nn-objidl-ipersistfile
// The test may change arguments/working directory only on its explicit copied link;
// it never repairs or replaces an installer-created shortcut target.
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

namespace Villaintrade.Acceptance
{
    [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
    internal class ShellLinkObject { }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
    internal interface IShellLinkW
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int count, IntPtr findData, uint flags);
        void GetIDList(out IntPtr value);
        void SetIDList(IntPtr value);
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int count);
        void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int count);
        void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int count);
        void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string value);
        void GetHotkey(out short value);
        void SetHotkey(short value);
        void GetShowCmd(out int value);
        void SetShowCmd(int value);
        void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder value, int count, out int index);
        void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string value, int index);
        void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string value, uint reserved);
        void Resolve(IntPtr window, uint flags);
        void SetPath([MarshalAs(UnmanagedType.LPWStr)] string value);
    }

    public sealed class ShortcutInfo
    {
        public string Target { get; set; }
        public string Arguments { get; set; }
        public string WorkingDirectory { get; set; }
    }

    public static class WindowsShellLink
    {
        public static ShortcutInfo Read(string filename)
        {
            object instance = new ShellLinkObject();
            try
            {
                ((IPersistFile)instance).Load(filename, 0); // STGM_READ
                var link = (IShellLinkW)instance;
                var target = new StringBuilder(32768);
                var arguments = new StringBuilder(32768);
                var directory = new StringBuilder(32768);
                link.GetPath(target, target.Capacity, IntPtr.Zero, 0);
                link.GetArguments(arguments, arguments.Capacity);
                link.GetWorkingDirectory(directory, directory.Capacity);
                return new ShortcutInfo { Target = target.ToString(), Arguments = arguments.ToString(), WorkingDirectory = directory.ToString() };
            }
            finally { Marshal.FinalReleaseComObject(instance); }
        }

        public static void ConfigureCopy(string filename, string arguments, string directory)
        {
            object instance = new ShellLinkObject();
            try
            {
                var persist = (IPersistFile)instance;
                persist.Load(filename, 2); // STGM_READWRITE; caller passes its copy.
                var link = (IShellLinkW)instance;
                link.SetArguments(arguments);
                link.SetWorkingDirectory(directory);
                // Deliberately no SetPath: a broken installer link must fail.
                persist.Save(filename, true);
            }
            finally { Marshal.FinalReleaseComObject(instance); }
        }
    }
}
