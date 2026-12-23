using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Principal;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("伊瑟助手")]
[assembly: AssemblyDescription("伊瑟助手")]
[assembly: AssemblyProduct("伊瑟助手")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class Launcher
{
    const string Title = "伊瑟助手";
    static readonly string Exe = Assembly.GetExecutingAssembly().Location;
    static readonly string Root = Path.GetDirectoryName(Exe);
#if BUNDLED
    static readonly string Pythonw = Path.Combine(Root, @"runtime\pythonw.exe");
    static bool Ready() { return File.Exists(Pythonw); }
    static void PrepareWithProgress() { throw new Exception("运行文件缺失，请重新安装伊瑟助手。"); }
#else
    static readonly string Python = Path.Combine(Root, @".venv\Scripts\python.exe");
    static readonly string Pythonw = Path.Combine(Root, @".venv\Scripts\pythonw.exe");
    static readonly string Requirements = Path.Combine(Root, "requirements-desktop.txt");
    static readonly string Stamp = Path.Combine(Root, @".venv\.etheria_deps_v3");

    static bool Ready()
    {
        return File.Exists(Python) && File.Exists(Pythonw) && File.Exists(Stamp)
            && File.GetLastWriteTimeUtc(Stamp) >= File.GetLastWriteTimeUtc(Requirements);
    }

    static void Install(string command, string arguments)
    {
        var info = new ProcessStartInfo(command, arguments) {
            WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardError = true, RedirectStandardOutput = true
        };
        using (var child = Process.Start(info))
        {
            child.BeginOutputReadLine();
            string error = child.StandardError.ReadToEnd();
            child.WaitForExit();
            if (child.ExitCode != 0)
                throw new Exception("环境准备失败，请检查 Python 3.11 和网络连接。\n" +
                    error.Substring(Math.Max(0, error.Length - 750)));
        }
    }

    static void Prepare()
    {
        if (!File.Exists(Python) || !File.Exists(Pythonw))
        {
            try { Install("py.exe", "-3.11 -m venv .venv"); }
            catch (Win32Exception e)
            {
                if (e.NativeErrorCode != 2) throw;
                Install("python.exe", "-m venv .venv");
            }
        }
        Install(Python, "-m pip install --disable-pip-version-check -r requirements-desktop.txt");
        File.WriteAllText(Stamp, "");
    }

    static void PrepareWithProgress()
    {
        Exception failure = null;
        using (var dialog = new Form {
            Text = Title, Width = 410, Height = 136, ControlBox = false,
            StartPosition = FormStartPosition.CenterScreen, FormBorderStyle = FormBorderStyle.FixedDialog
        })
        {
            dialog.Controls.Add(new Label { Left = 24, Top = 19, Width = 360,
                Text = "正在准备运行环境，首次安装可能需要几分钟…" });
            dialog.Controls.Add(new ProgressBar { Left = 24, Top = 53, Width = 344,
                Height = 14, Style = ProgressBarStyle.Marquee });
            dialog.Shown += async delegate {
                try { await Task.Run((Action)Prepare); }
                catch (Exception e) { failure = e; }
                finally { dialog.Close(); }
            };
            dialog.ShowDialog();
        }
        if (failure != null) throw failure;
    }
#endif

    internal static ProcessStartInfo StartInfo(bool elevated)
    {
        // Request consent for this launcher only. No user-provided commands or arguments.
        if (!elevated)
            return new ProcessStartInfo(Exe) {
                UseShellExecute = true, Verb = "runas", WorkingDirectory = Root
            };
        return new ProcessStartInfo(Pythonw, "-X utf8 -m etheria_tool") {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Root
        };
    }

    [STAThread]
    static int Main()
    {
        Application.EnableVisualStyles();
        try
        {
            if (!File.Exists(Path.Combine(Root, @"etheria_tool\__main__.py")) || !File.Exists(Path.Combine(Root, "requirements-desktop.txt")))
                throw new Exception("找不到助手文件。请将启动器放回项目目录，桌面请使用快捷方式。");
            bool elevated;
            using (var identity = WindowsIdentity.GetCurrent())
                elevated = new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator);

            if (!Ready())
            {
                if (elevated)
                    throw new Exception("请直接双击伊瑟助手，在普通权限下完成首次安装。");
                PrepareWithProgress();
            }
            using (var child = Process.Start(StartInfo(elevated)))
            {
                if (elevated && child.WaitForExit(4000) && child.ExitCode != 0)
                    throw new Exception("助手启动失败，请查看 automation-runs 下的 desktop.log，或重新安装。");
            }
            return 0;
        }
        catch (Exception e)
        {
            var win = e as Win32Exception;
            if (win != null && win.NativeErrorCode == 1223) return 0;
            MessageBox.Show(e.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
