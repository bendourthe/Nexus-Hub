// Transparent stdio tap for the rig: runs the real executable named in tap.cfg and logs every line both ways.
// C# 5 only (the .NET Framework csc). tap.cfg line 1 = real executable, line 2 = log directory.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;

static class Tap
{
    static readonly object Gate = new object();
    static StreamWriter Log;

    static void Write(string dir, string line)
    {
        lock (Gate) { Log.WriteLine(DateTime.UtcNow.ToString("o") + "\t" + dir + "\t" + line); Log.Flush(); }
    }

    static void Pump(Stream from, Stream to, string dir, bool closeTo)
    {
        var buffer = new byte[65536];
        var pending = new MemoryStream();
        try
        {
            int n;
            while ((n = from.Read(buffer, 0, buffer.Length)) > 0)
            {
                to.Write(buffer, 0, n); to.Flush();
                for (int i = 0; i < n; i++)
                {
                    if (buffer[i] == (byte)'\n') { Write(dir, Encoding.UTF8.GetString(pending.ToArray()).TrimEnd('\r')); pending.SetLength(0); }
                    else { pending.WriteByte(buffer[i]); }
                }
            }
        }
        catch (Exception) { }
        if (pending.Length > 0) { Write(dir, Encoding.UTF8.GetString(pending.ToArray())); }
        if (closeTo) { try { to.Close(); } catch (Exception) { } }
    }

    static string Quote(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) { return a; }
        return "\"" + a.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    }

    static int Main(string[] args)
    {
        string self = AppDomain.CurrentDomain.BaseDirectory;
        string[] cfg = File.ReadAllLines(Path.Combine(self, "tap.cfg"));
        Directory.CreateDirectory(cfg[1]);
        Log = new StreamWriter(Path.Combine(cfg[1], "tap-" + Process.GetCurrentProcess().Id + ".log"), true, new UTF8Encoding(false));
        var parts = new string[args.Length];
        for (int i = 0; i < args.Length; i++) { parts[i] = Quote(args[i]); }
        var info = new ProcessStartInfo(cfg[0], string.Join(" ", parts));
        info.UseShellExecute = false; info.CreateNoWindow = true;
        info.RedirectStandardInput = true; info.RedirectStandardOutput = true; info.RedirectStandardError = true;
        Write("start", cfg[0] + " " + string.Join(" ", parts));
        var child = Process.Start(info);
        var t1 = new Thread(() => Pump(Console.OpenStandardInput(), child.StandardInput.BaseStream, "to-codex", true));
        var t2 = new Thread(() => Pump(child.StandardOutput.BaseStream, Console.OpenStandardOutput(), "from-codex", false));
        var t3 = new Thread(() => Pump(child.StandardError.BaseStream, Console.OpenStandardError(), "stderr", false));
        t1.IsBackground = true; t2.Start(); t3.Start(); t1.Start();
        child.WaitForExit();
        t2.Join(2000); t3.Join(2000);
        Write("exit", child.ExitCode.ToString());
        return child.ExitCode;
    }
}
