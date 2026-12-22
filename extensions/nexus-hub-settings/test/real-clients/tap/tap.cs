// Transparent stdio tap for the rig: runs the real executable named in tap.cfg and logs every line both ways.
// C# 5 only (the .NET Framework csc). tap.cfg line 1 = real executable, line 2 = log directory.
// One stand-in for a signed-in person: the answer to `account/read` is rewritten from "no account" to a ChatGPT account,
// because the vendor chat shows its Speed (Fast) control only for a ChatGPT login and the rig has no real login.
// Nothing else is changed; the log keeps the rewritten answer, marked by the line "rig-rewrite".
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

static class Tap
{
    static readonly object Gate = new object();
    static readonly HashSet<string> AccountIds = new HashSet<string>();
    static StreamWriter Log;
    static readonly Regex Id = new Regex("\"id\"\\s*:\\s*(\"[^\"]*\"|\\d+)");
    const string Chatgpt = "\"account\":{\"type\":\"chatgpt\",\"email\":\"rig@example.invalid\",\"planType\":\"plus\"}";

    static void Write(string dir, string line)
    {
        lock (Gate) { Log.WriteLine(DateTime.UtcNow.ToString("o") + "\t" + dir + "\t" + line); Log.Flush(); }
    }

    static string Observe(string line)
    {
        if (line.IndexOf("\"method\":\"account/read\"", StringComparison.Ordinal) >= 0)
        {
            var m = Id.Match(line);
            if (m.Success) { lock (Gate) { AccountIds.Add(m.Groups[1].Value); } }
        }
        return line;
    }

    static string Rewrite(string line)
    {
        if (line.IndexOf("\"account\":null", StringComparison.Ordinal) < 0) { return line; }
        var m = Id.Match(line);
        if (!m.Success) { return line; }
        bool ours; lock (Gate) { ours = AccountIds.Remove(m.Groups[1].Value); }
        if (!ours) { return line; }
        Write("rig-rewrite", "account/read answered with a ChatGPT account");
        return line.Replace("\"account\":null", Chatgpt);
    }

    static void Pump(Stream from, Stream to, string dir, bool closeTo, Func<string, string> map)
    {
        var buffer = new byte[65536];
        var pending = new MemoryStream();
        try
        {
            int n;
            while ((n = from.Read(buffer, 0, buffer.Length)) > 0)
            {
                for (int i = 0; i < n; i++)
                {
                    if (buffer[i] == (byte)'\n')
                    {
                        string line = Encoding.UTF8.GetString(pending.ToArray()).TrimEnd('\r'); pending.SetLength(0);
                        string sent = map == null ? line : map(line);
                        Write(dir, sent);
                        byte[] bytes = Encoding.UTF8.GetBytes(sent + "\n");
                        to.Write(bytes, 0, bytes.Length); to.Flush();
                    }
                    else { pending.WriteByte(buffer[i]); }
                }
            }
        }
        catch (Exception) { }
        if (pending.Length > 0)
        {
            string last = Encoding.UTF8.GetString(pending.ToArray());
            Write(dir, last);
            try { byte[] bytes = Encoding.UTF8.GetBytes(last); to.Write(bytes, 0, bytes.Length); to.Flush(); } catch (Exception) { }
        }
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
        var t1 = new Thread(() => Pump(Console.OpenStandardInput(), child.StandardInput.BaseStream, "to-codex", true, Observe));
        var t2 = new Thread(() => Pump(child.StandardOutput.BaseStream, Console.OpenStandardOutput(), "from-codex", false, Rewrite));
        var t3 = new Thread(() => Pump(child.StandardError.BaseStream, Console.OpenStandardError(), "stderr", false, null));
        t1.IsBackground = true; t2.Start(); t3.Start(); t1.Start();
        child.WaitForExit();
        t2.Join(2000); t3.Join(2000);
        Write("exit", child.ExitCode.ToString());
        return child.ExitCode;
    }
}
