// Native, local companion for the left-only A14 QEMU window.
// No hotkeys, keyboard capture, phone APIs or network listeners.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

sealed class A14Panel : Form, IMessageFilter {
    readonly string root;
    readonly Process guest;
    readonly Timer timer = new Timer();
    bool positioned;
    string nextTile;
    readonly Stopwatch pending = new Stopwatch();
    readonly Stopwatch modeClick = new Stopwatch();
    string lastMode;
    string heldSwitch;
    readonly List<Button> faceplate = new List<Button>();
    readonly Queue<string> turns = new Queue<string>();
    readonly Color ink = Color.FromArgb(229, 234, 243);
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr window, out Rect bounds);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll", EntryPoint="SetWindowLongPtrW")]
    static extern IntPtr SetOwner(IntPtr window, int index, IntPtr owner);

    [STAThread]
    static int Main(string[] args) {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        // Self-test mode for layout verification: A14Panel.exe selftest [fontpt]
        if (args.Length >= 1 && args[0] == "selftest") {
            float pt = args.Length > 1 ? float.Parse(args[1]) : 10f;
            var f = new A14Panel(null, null, pt);
            Console.WriteLine("form ClientSize=" + f.ClientSize + " Size=" + f.Size);
            foreach (Control c in f.Controls) {
                Console.WriteLine(c.GetType().Name + " text=" + c.Text + " bounds=" + c.Bounds);
            }
            Application.Run(f);
            return 0;
        }
        int pid;
        if (args.Length != 2 || !Int32.TryParse(args[1], out pid)) return 2;
        var session = new DirectoryInfo(args[0]);
        if (!session.Exists || !System.Text.RegularExpressions.Regex.IsMatch(session.Name,
            @"^qnx-serial-rpc\.[a-f0-9]{32}$") ||
            !String.Equals(session.Parent.FullName, Path.GetFullPath("tmp"), StringComparison.OrdinalIgnoreCase) ||
            (session.Attributes & FileAttributes.ReparsePoint) != 0) return 2;
        try {
            using (var p = Process.GetProcessById(pid)) {
                if (p.ProcessName != "qemu-system-x86_64") return 2;
                // One scale only: a normal UI font; TextRenderer measures its
                // real pixel size at the display's DPI.
                Application.Run(new A14Panel(session.FullName, p, 9f));
            }
        } catch (ArgumentException) { return 2; }
        return 0;
    }

    int bw, bh, pad, curY;
    int ColX(int col) { return pad + col * (bw + pad); }

    A14Panel(string path, Process p, float fontPt) {
        root = path; guest = p;
        Text = "GR86 Controls";
        FormBorderStyle = FormBorderStyle.FixedToolWindow;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.None;  // layout is measured from the real font metrics
        BackColor = Color.FromArgb(21, 25, 34);
        ForeColor = ink;
        Font = new Font("Segoe UI", fontPt);
        // Every size derives from the rendered text at the current DPI/font,
        // measured once (no DPI multiplication anywhere else).
        pad = 5;
        bh = TextRenderer.MeasureText("Ag", Font).Height + 10;
        bw = TextRenderer.MeasureText("Seek down", Font).Width + 12;
        curY = pad;
        var home = Key("Home", ColX(0), NextY(), bw, bh, delegate { Press("HOME"); });
        home.BackColor = Color.FromArgb(17, 93, 159);
        home.Font = new Font("Segoe UI Semibold", fontPt + 1);
        Key("Back", ColX(1), curY, bw, bh, delegate { Press("BACK"); }); curY += bh + pad;
        Key("Phone", ColX(0), curY, bw, bh, delegate { Press("PHONE"); });
        Key("Apps", ColX(1), curY, bw, bh, delegate { Press("APPS"); }); curY += bh + pad;
        Key("Radio", ColX(0), curY, bw, bh, delegate { Press("RADIO"); });
        Key("Media", ColX(1), curY, bw, bh, delegate { Press("MEDIA"); }); curY += bh + pad;
        Key("Settings", ColX(0), curY, bw * 2 + pad, bh, delegate { Press("SETTINGS"); }); curY += bh + pad;
        Knob("Volume", "VOL", "POWER", "P", "Vol -", "Vol +");
        Knob("Tune", "TUNE", "TUNE", "T", "Tune -", "Tune +");
        SwitchKey("Seek -", "SEEKDOWN", "S", ColX(0), curY, bw);
        SwitchKey("Seek +", "SEEKUP", "U", ColX(1), curY, bw); curY += bh + pad;
        Key("Dealer", ColX(0), curY, bw, bh, delegate { Press("DEALER"); });
        Key("Factory", ColX(1), curY, bw, bh, delegate { Press("FACTORY"); }); curY += bh + pad;
        SteeringWheel();
        ClientSize = new Size(ColX(1) + bw + pad, curY);
        timer.Interval = 120;
        timer.Tick += delegate { RefreshState(); };
        Shown += delegate { RefreshState(); Application.AddMessageFilter(this); timer.Start(); };
        FormClosed += delegate { Application.RemoveMessageFilter(this); ReleaseSwitch(); timer.Dispose(); };
    }

    int NextY() { int y = curY; return y; }

    // Emulator stand-in for the meter (MID) steering switches. The real switch
    // frames travel UART -> CANMiddle -> MeterCore devctl inside QNX with an
    // undecoded format, so these buttons drive the Stage-1 PPS page switcher
    // (.agents\tasks\emu-cluster-1to1\cluster-page.ps1) instead.
    const string ClusterPage = @"..\..\..\..\..\.agents\tasks\emu-cluster-1to1\cluster-page.ps1";
    readonly List<Button> wheel = new List<Button>();
    Label wheelStatus;
    Process wheelJob;
    string wheelAction;

    Label Caption(string text, Font font, Color color) {
        int width = bw * 2 + pad;
        var label = new Label { Text = text, Font = font, ForeColor = color, AutoSize = false };
        label.SetBounds(ColX(0), curY, width, TextRenderer.MeasureText(text, font,
            new Size(width, 0), TextFormatFlags.WordBreak).Height);
        Controls.Add(label);
        curY += label.Height + pad;
        return label;
    }

    void SteeringWheel() {
        curY += pad;
        Caption("Steering Wheel", new Font("Segoe UI Semibold", Font.Size + 1), ink);
        Caption("Emulator stand-in: cycles cluster pages over PPS, not the real switch protocol.",
            new Font("Segoe UI", Font.Size - 1), Color.FromArgb(150, 160, 178));
        int third = (bw * 2 - pad) / 3;
        int[] x = { ColX(0), ColX(0) + third + pad, ColX(0) + (third + pad) * 2 };
        WheelKey("Back", "clear", x[0], third);
        WheelKey("Up", "-Prev", x[1], third); curY += bh + pad;
        WheelKey("Left", "-Prev", x[0], third);
        WheelKey("Select", "volume", x[1], third);
        WheelKey("Right", "-Next", x[2], third); curY += bh + pad;
        WheelKey("Down", "-Next", x[1], third); curY += bh + pad;
        wheelStatus = Caption("Cluster: (no press yet)", Font, ink);
        if (File.Exists(ClusterPage)) return;
        foreach (var button in wheel) button.Enabled = false;
        wheelStatus.Text = "cluster-page.ps1 not found";
    }

    void WheelKey(string title, string action, int x, int w) {
        var button = Key(title, x, curY, w, bh, delegate { Wheel(title, action); });
        button.AccessibleName = "Steering wheel " + title;
        wheel.Add(button);
    }

    void Wheel(string title, string action) {
        if (root == null || wheelJob != null) return;
        var start = new ProcessStartInfo("powershell.exe",
            String.Format("-NoProfile -ExecutionPolicy Bypass -File \"{0}\" {1} -ControlDir \"{2}\"",
                Path.GetFullPath(ClusterPage), action, root)) {
            UseShellExecute = false, CreateNoWindow = true };
        try { wheelJob = Process.Start(start); }
        catch (System.ComponentModel.Win32Exception e) { wheelStatus.Text = "start failed: " + e.Message; return; }
        wheelAction = title;
        foreach (var button in wheel) button.Enabled = false;
        wheelStatus.Text = title + ": sending...";
    }

    void WheelDone() {
        if (wheelJob == null || !wheelJob.HasExited) return;
        int code = wheelJob.ExitCode;
        wheelJob.Dispose();
        wheelJob = null;
        foreach (var button in wheel) button.Enabled = true;
        if (code != 0) { wheelStatus.Text = wheelAction + ": failed (rc " + code + ")"; return; }
        if (wheelAction == "Select") { wheelStatus.Text = "Cluster: volume popup"; return; }
        if (wheelAction == "Back") { wheelStatus.Text = "Cluster: popup cleared"; return; }
        var cycle = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(ClusterPage)), @"work\page-cycle.json");
        var match = System.Text.RegularExpressions.Regex.Match(
            File.Exists(cycle) ? File.ReadAllText(cycle) : "", "\"page\"\\s*:\\s*\"([^\"]+)\"");
        wheelStatus.Text = "Cluster: " + (match.Success ? match.Groups[1].Value : "?");
    }

    // Stage 2 fallback: the stock panel Home press does not leave Settings in the emulator
    // (evidence.md Phase 3 HOME). When Start-Stage2Mocks.ps1 has a guest mock running it writes
    // MockMarker; Home then also asks the mock's Director client for VIEW_MODE_HOME. Without the
    // marker (default boot) nothing extra runs.
    const string MockScript = @"..\..\..\..\..\headunit-emu\paired-a14\stage2-mocks\Send-MockKey.ps1";
    const string MockMarker = @"..\..\..\..\..\.agents\tasks\stage2-apps\work\mock-running";
    Process mockJob;

    void MockHome() {
        if (!File.Exists(MockMarker) || !File.Exists(MockScript)) return;
        if (mockJob != null && !mockJob.HasExited) return;
        if (mockJob != null) mockJob.Dispose();
        var start = new ProcessStartInfo("powershell.exe", String.Format(
            "-NoProfile -ExecutionPolicy Bypass -File \"{0}\" HOME", Path.GetFullPath(MockScript))) {
            UseShellExecute = false, CreateNoWindow = true };
        try { mockJob = Process.Start(start); }
        catch (System.ComponentModel.Win32Exception e) { mockJob = null; wheelStatus.Text = "Home fallback: " + e.Message; }
    }

    void Knob(string title, string axis, string push, string code, string lessText, string moreText) {
        int third = Math.Max((bw * 2 - pad) / 3, TextRenderer.MeasureText("Tune +", Font).Width + 8);
        var less = Key(lessText, ColX(0), curY, third, bh, delegate { Turn(axis + "DOWN"); });
        var press = SwitchKey("Push", push, code, ColX(0) + third + pad, curY, third);
        var more = Key(moreText, ColX(0) + (third + pad) * 2, curY, third, bh, delegate { Turn(axis + "UP"); });
        less.Tag = press.Tag = more.Tag = axis;
        less.AccessibleName = title + " decrease";
        more.AccessibleName = title + " increase";
        press.AccessibleName = title + " push";
        faceplate.Add(less);
        faceplate.Add(more);
        curY += bh + pad;
    }

    int wheelDelta;
    string wheelAxis;
    public bool PreFilterMessage(ref Message message) {
        if (message.Msg != 0x020A || !Enabled) return false; // WM_MOUSEWHEEL
        var target = GetChildAtPoint(PointToClient(Cursor.Position));
        string axis = target == null ? null : target.Tag as string;
        if (axis == null || !target.Enabled) return false;
        if (wheelAxis != axis) { wheelAxis = axis; wheelDelta = 0; }
        wheelDelta += (short)(message.WParam.ToInt64() >> 16);
        while (Math.Abs(wheelDelta) >= SystemInformation.MouseWheelScrollDelta) {
            int direction = Math.Sign(wheelDelta);
            Turn(axis + (direction > 0 ? "UP" : "DOWN"));
            wheelDelta -= direction * SystemInformation.MouseWheelScrollDelta;
        }
        return true;
    }

    Button SwitchKey(string title, string command, string code, int x, int y, int w) {
        bool mousePress = false;
        var button = Key(title, x, y, w, bh, delegate {
            if (!mousePress) Physical(command); // keyboard or accessibility invocation
            mousePress = false;
        });
        button.MouseDown += delegate(object sender, MouseEventArgs e) {
            if (e.Button != MouseButtons.Left) return;
            mousePress = true;
            if (!Idle() || heldSwitch != null) return;
            try {
                File.WriteAllText(Path.Combine(root, "panel", "hold"), code, Encoding.ASCII);
                heldSwitch = code;
                if (!Physical(command)) ReleaseSwitch();
            } catch (IOException) { ReleaseSwitch(); }
        };
        button.MouseUp += delegate { if (heldSwitch == code) ReleaseSwitch(); };
        button.MouseCaptureChanged += delegate {
            if (!button.Capture && heldSwitch == code) ReleaseSwitch();
        };
        button.KeyDown += delegate { mousePress = false; };
        faceplate.Add(button);
        return button;
    }

    void ReleaseSwitch() {
        if (heldSwitch == null) return;
        try {
            File.Delete(Path.Combine(root, "panel", "hold"));
            heldSwitch = null;
        } catch (IOException) { /* Retry when the shared reader releases the file. */ }
    }

    bool Idle() {
        string state = ReadState("panel");
        return (state == "ready" || state == "consumed") &&
               !File.Exists(Path.Combine(root, "panel", "tap")) &&
               !File.Exists(Path.Combine(root, "navigation", "tap"));
    }

    bool Physical(string command) {
        nextTile = null;
        return Idle() && Send("panel",command);
    }

    void Turn(string command) {
        turns.Enqueue(command);
        DispatchTurn();
    }

    void DispatchTurn() {
        if (turns.Count > 0 && heldSwitch == null && Physical(turns.Peek())) turns.Dequeue();
    }

    Button Key(string title, int x, int y, int w, int h, EventHandler action) {
        var b = new Button { Text = title, TabStop = true, FlatStyle = FlatStyle.Flat,
            BackColor = Color.FromArgb(46, 54, 69), ForeColor = ink, Cursor = Cursors.Hand };
        b.FlatAppearance.BorderSize = 0;
        b.FlatAppearance.MouseOverBackColor = title == "Home" ? Color.FromArgb(21, 103, 173) : Color.FromArgb(54, 63, 81);
        b.FlatAppearance.MouseDownBackColor = title == "Home" ? Color.FromArgb(14, 82, 142) : Color.FromArgb(38, 44, 58);
        b.SetBounds(x, y, w, h);
        if (action != null) b.Click += action;
        Controls.Add(b);
        return b;
    }

    bool Send(string route, string command) {
        string temp=Path.Combine(root, route, "ui-"+Guid.NewGuid().ToString("N"));
        try {
            File.WriteAllText(temp, command, Encoding.ASCII);
            File.Move(temp,Path.Combine(root,route,"tap"));
            return true;
        } catch (IOException) {
            try { File.Delete(temp); } catch (IOException) { }
        } catch (UnauthorizedAccessException) { }
        return false;
    }

    void Press(string command) {
        nextTile=null;
        if (!Idle()) return;
        if (command=="FACTORY" || command=="DEALER") {
            if (lastMode==command && modeClick.IsRunning &&
                    modeClick.ElapsedMilliseconds<=SystemInformation.DoubleClickTime) return;
            if (Send("panel",command)) {
                modeClick.Restart();
                lastMode=command;
            }
            return;
        }
        string page=ReadState("navigation");
        if (command=="BACK" && (page=="factory" || page=="dealer")) {
            Send("navigation",page.ToUpperInvariant()+"_EXIT");
            return;
        }
        if (command=="BACK" && (page=="close" || page=="back")) {
            Send("navigation","BACK");
            return;
        }
        if (page=="home" && command!="HOME") {
            if (command!="BACK") Send("navigation",command);
            return;
        }
        if (!Send("panel","HOME")) return;
        if (command=="HOME") MockHome();
        if (command!="HOME" && command!="BACK") {
            nextTile=command;
            pending.Restart();
        }
    }

    string ReadState(string route, string file="state") {
        try {
            using (var stream = File.Open(Path.Combine(root,route,file),FileMode.Open,
                       FileAccess.Read,FileShare.ReadWrite | FileShare.Delete))
            using (var text = new StreamReader(stream, Encoding.ASCII))
                return stream.Length>60 ? "" : text.ReadToEnd().Trim();
        } catch (IOException) { return ""; }
          catch (UnauthorizedAccessException) { return ""; }
    }

    void RefreshState() {
        if (guest != null && guest.HasExited) { Close(); return; }
        if (guest != null && !positioned) {
            guest.Refresh();
            Rect r;
            if (GetWindowRect(guest.MainWindowHandle,out r) && r.Right-r.Left>200) {
                var area=Screen.FromHandle(guest.MainWindowHandle).WorkingArea;
                int x = r.Right+8+Width<=area.Right ? r.Right+8 : r.Left-8-Width;
                if (x<area.Left) x=area.Right-Width-12;
                Location = new Point(Math.Max(area.Left,x),
                            Math.Max(area.Top,Math.Min(area.Bottom-Height,r.Top+10)));
                // An owned window stays above its emulator, without floating
                // over unrelated applications. Reposition only once.
                SetOwner(Handle,-8,guest.MainWindowHandle);
                BringToFront();
                positioned=true;
            }
        }
        if (root == null) return;  // selftest layout check only
        WheelDone();
        string state=ReadState("panel");
        if (state=="closed") { Close(); return; }
        bool fullPanel = ReadState("panel","capabilities") == "A";
        foreach (var button in faceplate) button.Enabled = fullPanel;
        if (fullPanel) DispatchTurn(); else turns.Clear();
        if (heldSwitch != null && (MouseButtons & MouseButtons.Left) == 0) ReleaseSwitch();
        if (nextTile==null) return;
        // Expiration only cancels a stale click. The screen match, verified
        // again by QEMU before input, is the sole condition for a tile tap.
        if (pending.Elapsed > TimeSpan.FromSeconds(5)) { nextTile=null; return; }
        if (state=="consumed" && ReadState("navigation")=="home") {
            Send("navigation",nextTile);
            nextTile=null;
        }
    }
}
