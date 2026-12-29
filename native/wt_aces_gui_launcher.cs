using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using Microsoft.Win32;
using Path = System.IO.Path;

namespace WtAcesGuiLauncher
{
    public class ServerPreset
    {
        public string name { get; set; }
        public string ip { get; set; }
        public int port { get; set; }
    }

    public class LauncherPrefs
    {
        public string server_ip { get; set; }
        public int pubcfg_port { get; set; }
        public string aces_path { get; set; }
        public string resolution { get; set; }
        public string quality { get; set; }
        public bool sound { get; set; }
        public bool auto_login { get; set; }
        public bool skip_hash_check { get; set; }
        public List<ServerPreset> presets { get; set; }

        public LauncherPrefs()
        {
            server_ip = "127.0.0.1";
            pubcfg_port = 43173;
            aces_path = "";
            resolution = "1280x720";
            quality = "medium";
            sound = true;
            auto_login = false;
            skip_hash_check = false;
            presets = new List<ServerPreset>();
        }
    }

    public class HealthCheckResult
    {
        public bool acesOk;
        public string acesMsg;
        public string acesSha;
        public bool bundleOk;
        public string bundleMsg;
        public bool runtimeOk;
        public string runtimeMsg;
        public bool serverOk;
        public string serverMsg;
        public long rttMs;
    }

    public static class Program
    {
        public const string ExpectedAcesVersion = "2.63.0.47";
        public const string ExpectedAcesSha256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8";

        [STAThread]
        public static int Main(string[] args)
        {
            bool smokeTest = false;
            string screenshotPath = "";
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i] ?? "";
                if (string.Equals(a, "--smoke-test", StringComparison.OrdinalIgnoreCase))
                {
                    smokeTest = true;
                }
                else if (string.Equals(a, "--screenshot", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
                {
                    screenshotPath = args[++i];
                }
            }

            LauncherApp app = new LauncherApp(smokeTest, screenshotPath);
            return app.Run();
        }
    }

    public class LauncherApp
    {
        private readonly bool _smokeTest;
        private readonly string _screenshotPath;
        private readonly string _exeDir;
        private readonly string _launcherRoot;
        private readonly string _runtimeDir;
        private readonly string _clientRuntimeDir;
        private readonly string _prefsPath;
        private readonly JavaScriptSerializer _json = new JavaScriptSerializer();

        private LauncherPrefs _prefs;
        private Window _win;
        private Process _activeProc;
        private int _activeChildPid;
        private bool _isShuttingDown;
        private int _navIndex;
        private string _lastAcesSha = "";
        private string _lastAcesShaPath = "";
        private bool _lastAcesOk;
        private bool _lastBundleOk;
        private bool _lastRuntimeOk;
        private string _lastServerStatusText = "尚未测速";
        private bool _lastServerOk;
        private readonly object _logLock = new object();
        private readonly StringBuilder _logBuffer = new StringBuilder();

        // Controls
        private Button[] _navButtons;
        private UIElement[] _pages;
        private TextBlock _heroVersionText;
        private TextBlock _heroStatusText;
        private Border _heroStatusPill;
        private TextBlock _heroStatusPillText;
        private TextBlock _heroServerText;
        private TextBlock _heroHashShortText;
        private TextBox _homeServerIp;
        private TextBox _homePubCfgPort;
        private ComboBox _presetCombo;
        private TextBlock _homePingText;
        private Ellipse _homePingDot;
        private ComboBox _homeResCombo;
        private ComboBox _homeQualityCombo;
        private CheckBox _homeSoundCheck;
        private CheckBox _homeAutoLoginCheck;

        private TextBox _setAcesPath;
        private TextBlock _setAcesHashText;
        private ComboBox _setResCombo;
        private ComboBox _setQualityCombo;
        private CheckBox _setSoundCheck;
        private CheckBox _setAutoLoginCheck;
        private CheckBox _setSkipHashCheck;

        private TextBlock _chkAcesStatus;
        private TextBlock _chkAcesDetail;
        private Ellipse _chkAcesDot;
        private TextBlock _chkBundleStatus;
        private TextBlock _chkBundleDetail;
        private Ellipse _chkBundleDot;
        private TextBlock _chkServerStatus;
        private TextBlock _chkServerDetail;
        private Ellipse _chkServerDot;
        private TextBlock _chkRuntimeStatus;
        private TextBlock _chkRuntimeDetail;
        private Ellipse _chkRuntimeDot;

        private TextBox _logTextBox;
        private TextBlock _dockSummaryText;
        private TextBlock _dockSubText;
        private Button _dockLaunchBtn;
        private Ellipse _dockDot;

        private bool _syncingUi;

        public LauncherApp(bool smokeTest, string screenshotPath)
        {
            _smokeTest = smokeTest;
            _screenshotPath = screenshotPath ?? "";
            _exeDir = Path.GetDirectoryName(Process.GetCurrentProcess().MainModule.FileName);
            _launcherRoot = ResolveLauncherRoot(_exeDir);
            _runtimeDir = Path.Combine(_launcherRoot, "runtime");
            _clientRuntimeDir = Path.Combine(_runtimeDir, "client-gui");
            _prefsPath = Path.Combine(_runtimeDir, "lobby_client_prefs.json");
            _prefs = LoadPrefs();
            if (string.IsNullOrEmpty(_prefs.aces_path) || !File.Exists(_prefs.aces_path))
            {
                string detected = AutoDetectAcesPath();
                if (!string.IsNullOrEmpty(detected))
                {
                    _prefs.aces_path = detected;
                }
            }
        }

        private static string ResolveLauncherRoot(string exeDir)
        {
            if (File.Exists(Path.Combine(exeDir, "build", "wt_aces_launcher.exe")))
                return exeDir;
            string nested = Path.Combine(exeDir, "wt-aces-launcher");
            if (File.Exists(Path.Combine(nested, "build", "wt_aces_launcher.exe")))
                return nested;
            DirectoryInfo parent = Directory.GetParent(exeDir);
            if (parent != null && File.Exists(Path.Combine(parent.FullName, "build", "wt_aces_launcher.exe")))
                return parent.FullName;
            return exeDir;
        }

        private string AutoDetectAcesPath()
        {
            List<string> candidates = new List<string>();
            candidates.Add(Path.Combine(_exeDir, "win64", "aces.exe"));
            DirectoryInfo lrParent = Directory.GetParent(_launcherRoot);
            if (lrParent != null)
            {
                candidates.Add(Path.Combine(lrParent.FullName, "win64", "aces.exe"));
            }
            candidates.Add(Path.Combine(_launcherRoot, "win64", "aces.exe"));
            candidates.Add(Path.Combine(_launcherRoot, "WarThunder-2.63.0.47", "win64", "aces.exe"));
            if (lrParent != null)
            {
                candidates.Add(Path.Combine(lrParent.FullName, "WarThunder-2.63.0.47", "win64", "aces.exe"));
            }
            candidates.Add(@"D:\Program Files (x86)\WarThunder\win64\aces.exe");
            candidates.Add(@"C:\Program Files (x86)\Steam\steamapps\common\War Thunder\win64\aces.exe");
            candidates.Add(@"D:\SteamLibrary\steamapps\common\War Thunder\win64\aces.exe");

            for (int i = 0; i < candidates.Count; i++)
            {
                try
                {
                    string c = candidates[i];
                    if (!string.IsNullOrEmpty(c) && File.Exists(c))
                        return Path.GetFullPath(c);
                }
                catch { }
            }
            return "";
        }

        private LauncherPrefs LoadPrefs()
        {
            LauncherPrefs p = new LauncherPrefs();
            try
            {
                if (File.Exists(_prefsPath))
                {
                    string raw = File.ReadAllText(_prefsPath, Encoding.UTF8);
                    LauncherPrefs loaded = _json.Deserialize<LauncherPrefs>(raw);
                    if (loaded != null)
                    {
                        if (!string.IsNullOrEmpty(loaded.server_ip)) p.server_ip = loaded.server_ip.Trim();
                        if (loaded.pubcfg_port > 0 && loaded.pubcfg_port <= 65535) p.pubcfg_port = loaded.pubcfg_port;
                        if (!string.IsNullOrEmpty(loaded.aces_path)) p.aces_path = loaded.aces_path.Trim();
                        if (!string.IsNullOrEmpty(loaded.resolution)) p.resolution = loaded.resolution.Trim();
                        if (!string.IsNullOrEmpty(loaded.quality)) p.quality = loaded.quality.Trim().ToLowerInvariant();
                        p.sound = loaded.sound;
                        p.auto_login = loaded.auto_login;
                        p.skip_hash_check = loaded.skip_hash_check;
                        if (loaded.presets != null) p.presets = loaded.presets;
                    }
                }
            }
            catch { }
            if (p.presets == null || p.presets.Count == 0)
            {
                p.presets = new List<ServerPreset>();
                ServerPreset localPreset = new ServerPreset();
                localPreset.name = "本机测试 (127.0.0.1)";
                localPreset.ip = "127.0.0.1";
                localPreset.port = 43173;
                p.presets.Add(localPreset);
            }
            return p;
        }

        private void SavePrefs()
        {
            try
            {
                Directory.CreateDirectory(_runtimeDir);
                string raw = _json.Serialize(_prefs);
                File.WriteAllText(_prefsPath, raw, new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                AppendLog("[WARN] 保存配置失败: " + ex.Message);
            }
        }

        private static string GetBuildFile(string root, params string[] parts)
        {
            string cur = root;
            for (int i = 0; i < parts.Length; i++) cur = Path.Combine(cur, parts[i]);
            return cur;
        }

        private static string ComputeSha256(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (SHA256 sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(fs);
                StringBuilder sb = new StringBuilder(hash.Length * 2);
                for (int i = 0; i < hash.Length; i++)
                    sb.Append(hash[i].ToString("X2"));
                return sb.ToString();
            }
        }

        private static Color HexColor(string hex)
        {
            return (Color)ColorConverter.ConvertFromString(hex);
        }

        private static SolidColorBrush BrushHex(string hex)
        {
            SolidColorBrush b = new SolidColorBrush(HexColor(hex));
            b.Freeze();
            return b;
        }

        private static SolidColorBrush BrushArgb(byte a, byte r, byte g, byte b)
        {
            SolidColorBrush br = new SolidColorBrush(Color.FromArgb(a, r, g, b));
            br.Freeze();
            return br;
        }

        private string BuildWindowXaml()
        {
            return @"
<Window xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'
        xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'
        Title='WT ACES 启动器'
        Width='980' Height='640'
        WindowStartupLocation='CenterScreen'
        WindowStyle='None'
        AllowsTransparency='True'
        Background='Transparent'
        ResizeMode='NoResize'
        FontFamily='Segoe UI Variable, Microsoft YaHei UI, Segoe UI, sans-serif'>
  <Window.Resources>
    <SolidColorBrush x:Key='BgCanvas' Color='#0B0E14'/>
    <SolidColorBrush x:Key='BgSidebar' Color='#F210151E'/>
    <SolidColorBrush x:Key='BgCard' Color='#CC161D29'/>
    <SolidColorBrush x:Key='BgCardElevated' Color='#DF1C2534'/>
    <SolidColorBrush x:Key='BorderGlass' Color='#1CFFFFFF'/>
    <SolidColorBrush x:Key='BorderGlassStrong' Color='#30FFFFFF'/>
    <SolidColorBrush x:Key='Accent' Color='#38BDF8'/>
    <SolidColorBrush x:Key='AccentSoft' Color='#2938BDF8'/>
    <SolidColorBrush x:Key='Success' Color='#34D399'/>
    <SolidColorBrush x:Key='Warning' Color='#FBBF24'/>
    <SolidColorBrush x:Key='Danger' Color='#F87171'/>
    <SolidColorBrush x:Key='TextPrimary' Color='#F1F5F9'/>
    <SolidColorBrush x:Key='TextSecondary' Color='#94A3B8'/>
    <SolidColorBrush x:Key='TextMuted' Color='#64748B'/>

    <Style x:Key='GlassCard' TargetType='Border'>
      <Setter Property='Background' Value='{StaticResource BgCard}'/>
      <Setter Property='BorderBrush' Value='{StaticResource BorderGlass}'/>
      <Setter Property='BorderThickness' Value='1'/>
      <Setter Property='CornerRadius' Value='12'/>
      <Setter Property='Padding' Value='16'/>
    </Style>

    <Style x:Key='DarkTextBox' TargetType='TextBox'>
      <Setter Property='Background' Value='#111722'/>
      <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
      <Setter Property='CaretBrush' Value='{StaticResource Accent}'/>
      <Setter Property='BorderBrush' Value='{StaticResource BorderGlassStrong}'/>
      <Setter Property='BorderThickness' Value='1'/>
      <Setter Property='Padding' Value='10,0'/>
      <Setter Property='Height' Value='34'/>
      <Setter Property='FontSize' Value='13'/>
      <Setter Property='VerticalContentAlignment' Value='Center'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='TextBox'>
            <Border x:Name='bd' Background='{TemplateBinding Background}'
                    BorderBrush='{TemplateBinding BorderBrush}'
                    BorderThickness='{TemplateBinding BorderThickness}'
                    CornerRadius='8'>
              <ScrollViewer x:Name='PART_ContentHost' Margin='{TemplateBinding Padding}' VerticalAlignment='Center'/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsKeyboardFocused' Value='True'>
                <Setter TargetName='bd' Property='BorderBrush' Value='{StaticResource Accent}'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='NavButton' TargetType='Button'>
      <Setter Property='Background' Value='Transparent'/>
      <Setter Property='Foreground' Value='{StaticResource TextSecondary}'/>
      <Setter Property='BorderThickness' Value='0'/>
      <Setter Property='Padding' Value='14,10'/>
      <Setter Property='Margin' Value='0,2'/>
      <Setter Property='HorizontalContentAlignment' Value='Left'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='FontSize' Value='13.5'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='Button'>
            <Border x:Name='bd' Background='{TemplateBinding Background}' CornerRadius='9' Padding='{TemplateBinding Padding}'>
              <ContentPresenter HorizontalAlignment='Left' VerticalAlignment='Center'/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsMouseOver' Value='True'>
                <Setter TargetName='bd' Property='Background' Value='#18FFFFFF'/>
                <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='GhostButton' TargetType='Button'>
      <Setter Property='Background' Value='#14FFFFFF'/>
      <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
      <Setter Property='BorderBrush' Value='{StaticResource BorderGlassStrong}'/>
      <Setter Property='BorderThickness' Value='1'/>
      <Setter Property='Padding' Value='13,7'/>
      <Setter Property='FontSize' Value='12.5'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='Button'>
            <Border x:Name='bd' Background='{TemplateBinding Background}'
                    BorderBrush='{TemplateBinding BorderBrush}'
                    BorderThickness='{TemplateBinding BorderThickness}'
                    CornerRadius='8' Padding='{TemplateBinding Padding}'>
              <ContentPresenter HorizontalAlignment='Center' VerticalAlignment='Center'/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsMouseOver' Value='True'>
                <Setter TargetName='bd' Property='Background' Value='#24FFFFFF'/>
                <Setter TargetName='bd' Property='BorderBrush' Value='#45FFFFFF'/>
              </Trigger>
              <Trigger Property='IsEnabled' Value='False'>
                <Setter Property='Opacity' Value='0.45'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='PrimaryButton' TargetType='Button'>
      <Setter Property='Foreground' Value='#06131F'/>
      <Setter Property='FontWeight' Value='SemiBold'/>
      <Setter Property='FontSize' Value='14'/>
      <Setter Property='Padding' Value='24,10'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='BorderThickness' Value='0'/>
      <Setter Property='Background'>
        <Setter.Value>
          <LinearGradientBrush StartPoint='0,0' EndPoint='1,1'>
            <GradientStop Color='#38BDF8' Offset='0'/>
            <GradientStop Color='#0EA5E9' Offset='1'/>
          </LinearGradientBrush>
        </Setter.Value>
      </Setter>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='Button'>
            <Border x:Name='bd' Background='{TemplateBinding Background}' CornerRadius='10' Padding='{TemplateBinding Padding}'>
              <ContentPresenter HorizontalAlignment='Center' VerticalAlignment='Center'/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsMouseOver' Value='True'>
                <Setter TargetName='bd' Property='Opacity' Value='0.9'/>
              </Trigger>
              <Trigger Property='IsEnabled' Value='False'>
                <Setter TargetName='bd' Property='Opacity' Value='0.45'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='WinCtrlBtn' TargetType='Button'>
      <Setter Property='Width' Value='34'/>
      <Setter Property='Height' Value='28'/>
      <Setter Property='Background' Value='Transparent'/>
      <Setter Property='Foreground' Value='{StaticResource TextSecondary}'/>
      <Setter Property='BorderThickness' Value='0'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='FontSize' Value='13'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='Button'>
            <Border x:Name='bd' Background='{TemplateBinding Background}' CornerRadius='6'>
              <ContentPresenter HorizontalAlignment='Center' VerticalAlignment='Center'/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsMouseOver' Value='True'>
                <Setter TargetName='bd' Property='Background' Value='#22FFFFFF'/>
                <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='DarkCheck' TargetType='CheckBox'>
      <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
      <Setter Property='FontSize' Value='13'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='VerticalContentAlignment' Value='Center'/>
    </Style>

    <Style x:Key='DarkComboItem' TargetType='ComboBoxItem'>
      <Setter Property='Background' Value='#131A26'/>
      <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
      <Setter Property='Padding' Value='10,7'/>
      <Setter Property='FontSize' Value='13'/>
      <Setter Property='Cursor' Value='Hand'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='ComboBoxItem'>
            <Border x:Name='ibd' Background='{TemplateBinding Background}' Padding='{TemplateBinding Padding}' CornerRadius='5' Margin='2,1'>
              <ContentPresenter/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property='IsHighlighted' Value='True'>
                <Setter TargetName='ibd' Property='Background' Value='#2838BDF8'/>
                <Setter Property='Foreground' Value='#7DD3FC'/>
              </Trigger>
              <Trigger Property='IsSelected' Value='True'>
                <Setter TargetName='ibd' Property='Background' Value='#1D38BDF8'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key='DarkCombo' TargetType='ComboBox'>
      <Setter Property='Background' Value='#111722'/>
      <Setter Property='Foreground' Value='{StaticResource TextPrimary}'/>
      <Setter Property='BorderBrush' Value='{StaticResource BorderGlassStrong}'/>
      <Setter Property='BorderThickness' Value='1'/>
      <Setter Property='Height' Value='34'/>
      <Setter Property='FontSize' Value='13'/>
      <Setter Property='ItemContainerStyle' Value='{StaticResource DarkComboItem}'/>
      <Setter Property='Template'>
        <Setter.Value>
          <ControlTemplate TargetType='ComboBox'>
            <Grid>
              <ToggleButton x:Name='ToggleButton' Focusable='False'
                            IsChecked='{Binding Path=IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}'
                            ClickMode='Press' Cursor='Hand'>
                <ToggleButton.Template>
                  <ControlTemplate TargetType='ToggleButton'>
                    <Border x:Name='tbd' Background='#111722' BorderBrush='#30FFFFFF' BorderThickness='1' CornerRadius='8'>
                      <Grid>
                        <Grid.ColumnDefinitions>
                          <ColumnDefinition Width='*'/>
                          <ColumnDefinition Width='28'/>
                        </Grid.ColumnDefinitions>
                        <Path Grid.Column='1' HorizontalAlignment='Center' VerticalAlignment='Center'
                              Data='M0,0 L4,4 L8,0' Stroke='#94A3B8' StrokeThickness='1.5'/>
                      </Grid>
                    </Border>
                    <ControlTemplate.Triggers>
                      <Trigger Property='IsMouseOver' Value='True'>
                        <Setter TargetName='tbd' Property='BorderBrush' Value='#55FFFFFF'/>
                      </Trigger>
                      <Trigger Property='IsChecked' Value='True'>
                        <Setter TargetName='tbd' Property='BorderBrush' Value='#38BDF8'/>
                      </Trigger>
                    </ControlTemplate.Triggers>
                  </ControlTemplate>
                </ToggleButton.Template>
              </ToggleButton>
              <ContentPresenter x:Name='ContentSite' IsHitTestVisible='False'
                                Content='{TemplateBinding SelectionBoxItem}'
                                ContentTemplate='{TemplateBinding SelectionBoxItemTemplate}'
                                ContentTemplateSelector='{TemplateBinding ItemTemplateSelector}'
                                Margin='10,0,28,0' VerticalAlignment='Center' HorizontalAlignment='Left'>
                <ContentPresenter.Resources>
                  <Style TargetType='TextBlock'>
                    <Setter Property='Foreground' Value='#F1F5F9'/>
                  </Style>
                </ContentPresenter.Resources>
              </ContentPresenter>
              <TextBox x:Name='PART_EditableTextBox' Visibility='Hidden' IsReadOnly='{TemplateBinding IsReadOnly}'
                       Background='Transparent' Foreground='#F1F5F9' CaretBrush='#38BDF8' BorderThickness='0'
                       Margin='10,0,28,0' VerticalAlignment='Center' FontSize='13'/>
              <Popup x:Name='Popup' Placement='Bottom' IsOpen='{TemplateBinding IsDropDownOpen}'
                     AllowsTransparency='True' Focusable='False' PopupAnimation='Fade'>
                <Border MinWidth='{TemplateBinding ActualWidth}' MaxHeight='220' Margin='0,4,0,0'
                        Background='#131A26' BorderBrush='#30FFFFFF' BorderThickness='1' CornerRadius='8' Padding='2'>
                  <ScrollViewer SnapsToDevicePixels='True'>
                    <StackPanel IsItemsHost='True' KeyboardNavigation.DirectionalNavigation='Contained'/>
                  </ScrollViewer>
                </Border>
              </Popup>
            </Grid>
            <ControlTemplate.Triggers>
              <Trigger Property='IsEditable' Value='True'>
                <Setter TargetName='PART_EditableTextBox' Property='Visibility' Value='Visible'/>
                <Setter TargetName='ContentSite' Property='Visibility' Value='Hidden'/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>

  <Border CornerRadius='14' BorderBrush='#2AFFFFFF' BorderThickness='1' ClipToBounds='True'>
    <Border.Background>
      <LinearGradientBrush StartPoint='0,0' EndPoint='1,1'>
        <GradientStop Color='#0B0E14' Offset='0'/>
        <GradientStop Color='#0F1724' Offset='0.55'/>
        <GradientStop Color='#0B111C' Offset='1'/>
      </LinearGradientBrush>
    </Border.Background>
    <Grid>
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width='214'/>
        <ColumnDefinition Width='*'/>
      </Grid.ColumnDefinitions>

      <!-- Decorative ambient glow orbs (pure vector, zero proprietary assets) -->
      <Ellipse Grid.Column='1' Width='420' Height='420' HorizontalAlignment='Right' VerticalAlignment='Top'
               Margin='0,-190,-140,0' IsHitTestVisible='False'>
        <Ellipse.Fill>
          <RadialGradientBrush>
            <GradientStop Color='#2638BDF8' Offset='0'/>
            <GradientStop Color='#0038BDF8' Offset='1'/>
          </RadialGradientBrush>
        </Ellipse.Fill>
      </Ellipse>
      <Ellipse Grid.Column='1' Width='360' Height='360' HorizontalAlignment='Left' VerticalAlignment='Bottom'
               Margin='-120,0,0,-160' IsHitTestVisible='False'>
        <Ellipse.Fill>
          <RadialGradientBrush>
            <GradientStop Color='#1834D399' Offset='0'/>
            <GradientStop Color='#0034D399' Offset='1'/>
          </RadialGradientBrush>
        </Ellipse.Fill>
      </Ellipse>

      <!-- Left Sidebar -->
      <Border Grid.Column='0' Background='{StaticResource BgSidebar}' BorderBrush='{StaticResource BorderGlass}' BorderThickness='0,0,1,0'>
        <DockPanel Margin='14,16,14,14'>
          <StackPanel DockPanel.Dock='Top' Margin='4,0,4,18' x:Name='SidebarDrag'>
            <StackPanel Orientation='Horizontal' Margin='0,0,0,6'>
              <Border Width='30' Height='30' CornerRadius='8' Margin='0,0,10,0'>
                <Border.Background>
                  <LinearGradientBrush StartPoint='0,0' EndPoint='1,1'>
                    <GradientStop Color='#38BDF8' Offset='0'/>
                    <GradientStop Color='#0284C7' Offset='1'/>
                  </LinearGradientBrush>
                </Border.Background>
                <Path Data='M15,4 L25,21 L19,21 L15,13.5 L11,21 L5,21 Z' Fill='#06131F' Stretch='Uniform' Margin='6'/>
              </Border>
              <StackPanel VerticalAlignment='Center'>
                <TextBlock Text='WT ACES' Foreground='{StaticResource TextPrimary}' FontSize='15.5' FontWeight='Bold'/>
                <TextBlock Text='零改盘联机启动器' Foreground='{StaticResource TextMuted}' FontSize='11'/>
              </StackPanel>
            </StackPanel>
            <Border Background='#1438BDF8' BorderBrush='#3038BDF8' BorderThickness='1' CornerRadius='6' Padding='8,3' HorizontalAlignment='Left' Margin='0,6,0,0'>
              <TextBlock Text='客户端 2.63.0.47' Foreground='#7DD3FC' FontSize='11' FontWeight='SemiBold'/>
            </Border>
          </StackPanel>

          <StackPanel DockPanel.Dock='Bottom' Margin='4,10,4,0'>
            <Border Background='#12FFFFFF' BorderBrush='{StaticResource BorderGlass}' BorderThickness='1' CornerRadius='9' Padding='10,8'>
              <StackPanel>
                <TextBlock Text='运行隔离模式' Foreground='{StaticResource TextMuted}' FontSize='11'/>
                <TextBlock Text='内存重定向 · 零改 hosts' Foreground='{StaticResource Success}' FontSize='11.5' FontWeight='SemiBold' Margin='0,2,0,0'/>
                <TextBlock Text='免 Python · 单文件原生' Foreground='{StaticResource TextSecondary}' FontSize='10.5' Margin='0,2,0,0'/>
              </StackPanel>
            </Border>
          </StackPanel>

          <StackPanel x:Name='NavPanel'>
            <Button x:Name='NavHome' Style='{StaticResource NavButton}' Content='  主页 · 联机启动'/>
            <Button x:Name='NavSettings' Style='{StaticResource NavButton}' Content='  游戏与画质设置'/>
            <Button x:Name='NavHealth' Style='{StaticResource NavButton}' Content='  环境自检与诊断'/>
            <Button x:Name='NavLogs' Style='{StaticResource NavButton}' Content='  运行日志与目录'/>
          </StackPanel>
        </DockPanel>
      </Border>

      <!-- Right Main Content + Bottom Dock -->
      <Grid Grid.Column='1'>
        <Grid.RowDefinitions>
          <RowDefinition Height='44'/>
          <RowDefinition Height='*'/>
          <RowDefinition Height='76'/>
        </Grid.RowDefinitions>

        <!-- Titlebar -->
        <DockPanel Grid.Row='0' x:Name='TitleBar' Background='Transparent' LastChildFill='True'>
          <StackPanel DockPanel.Dock='Right' Orientation='Horizontal' Margin='0,0,10,0' VerticalAlignment='Center'>
            <Button x:Name='BtnMin' Style='{StaticResource WinCtrlBtn}' Content='─'/>
            <Button x:Name='BtnClose' Style='{StaticResource WinCtrlBtn}' Content='✕'/>
          </StackPanel>
          <StackPanel Orientation='Horizontal' VerticalAlignment='Center' Margin='22,0,0,0'>
            <TextBlock x:Name='HeaderBreadcrumb' Text='主页 · 联机启动' Foreground='{StaticResource TextSecondary}' FontSize='12.5'/>
          </StackPanel>
        </DockPanel>

        <!-- Pages -->
        <Grid Grid.Row='1' Margin='22,4,22,10'>
          <!-- PAGE 0: HOME -->
          <ScrollViewer x:Name='PageHome' VerticalScrollBarVisibility='Auto'>
            <StackPanel>
              <!-- Hero Banner -->
              <Border CornerRadius='14' Padding='20,18' Margin='0,0,0,14' BorderBrush='#2838BDF8' BorderThickness='1'>
                <Border.Background>
                  <LinearGradientBrush StartPoint='0,0' EndPoint='1,1'>
                    <GradientStop Color='#E8142132' Offset='0'/>
                    <GradientStop Color='#D8101824' Offset='1'/>
                  </LinearGradientBrush>
                </Border.Background>
                <Grid>
                  <Grid.ColumnDefinitions>
                    <ColumnDefinition Width='*'/>
                    <ColumnDefinition Width='Auto'/>
                  </Grid.ColumnDefinitions>
                  <StackPanel Grid.Column='0'>
                    <StackPanel Orientation='Horizontal' Margin='0,0,0,6'>
                      <Border x:Name='HeroStatusPill' Background='#2234D399' BorderBrush='#5534D399' BorderThickness='1' CornerRadius='999' Padding='9,2' Margin='0,0,8,0'>
                        <TextBlock x:Name='HeroStatusPillText' Text='检测中…' Foreground='#34D399' FontSize='11.5' FontWeight='SemiBold'/>
                      </Border>
                      <Border Background='#18FFFFFF' CornerRadius='999' Padding='9,2'>
                        <TextBlock x:Name='HeroVersionText' Text='War Thunder 2.63.0.47' Foreground='{StaticResource TextSecondary}' FontSize='11.5'/>
                      </Border>
                    </StackPanel>
                    <TextBlock Text='WT ACES 联机客户端' Foreground='{StaticResource TextPrimary}' FontSize='22' FontWeight='Bold'/>
                    <TextBlock x:Name='HeroStatusText' Text='正在核验本地官方原版客户端与启动组件…' Foreground='{StaticResource TextSecondary}' FontSize='12.5' Margin='0,4,0,0'/>
                  </StackPanel>
                  <StackPanel Grid.Column='1' VerticalAlignment='Center' HorizontalAlignment='Right'>
                    <TextBlock Text='目标服务器' Foreground='{StaticResource TextMuted}' FontSize='11' HorizontalAlignment='Right'/>
                    <TextBlock x:Name='HeroServerText' Text='127.0.0.1:43173' Foreground='#7DD3FC' FontSize='16' FontWeight='SemiBold' FontFamily='Cascadia Code, Consolas, monospace' HorizontalAlignment='Right' Margin='0,2,0,4'/>
                    <TextBlock x:Name='HeroHashShortText' Text='SHA-256: 校验中' Foreground='{StaticResource TextMuted}' FontSize='10.5' FontFamily='Cascadia Code, Consolas, monospace' HorizontalAlignment='Right'/>
                  </StackPanel>
                </Grid>
              </Border>

              <!-- Server Card -->
              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,14'>
                <StackPanel>
                  <DockPanel Margin='0,0,0,10'>
                    <StackPanel DockPanel.Dock='Right' Orientation='Horizontal' VerticalAlignment='Center'>
                      <Ellipse x:Name='HomePingDot' Width='8' Height='8' Fill='#64748B' Margin='0,0,6,0' VerticalAlignment='Center'/>
                      <TextBlock x:Name='HomePingText' Text='尚未测速' Foreground='{StaticResource TextSecondary}' FontSize='12' VerticalAlignment='Center'/>
                    </StackPanel>
                    <TextBlock Text='服务器连接' Foreground='{StaticResource TextPrimary}' FontSize='14.5' FontWeight='SemiBold'/>
                  </DockPanel>

                  <Grid Margin='0,0,0,10'>
                    <Grid.ColumnDefinitions>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='110'/>
                      <ColumnDefinition Width='Auto'/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column='0' Margin='0,0,10,0'>
                      <TextBlock Text='服务器 IPv4 地址（组网 / 局域网 / 公网）' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <TextBox x:Name='HomeServerIp' Style='{StaticResource DarkTextBox}'/>
                    </StackPanel>
                    <StackPanel Grid.Column='1' Margin='0,0,10,0'>
                      <TextBlock Text='PubCfg 端口' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <TextBox x:Name='HomePubCfgPort' Style='{StaticResource DarkTextBox}'/>
                    </StackPanel>
                    <Button x:Name='BtnHomePing' Grid.Column='2' Style='{StaticResource GhostButton}' Content='测试连接' VerticalAlignment='Bottom' Height='34' Padding='16,0'/>
                  </Grid>

                  <Grid>
                    <Grid.ColumnDefinitions>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='Auto'/>
                      <ColumnDefinition Width='Auto'/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column='0' Margin='0,0,8,0'>
                      <TextBlock Text='常用服务器预设' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <ComboBox x:Name='PresetCombo' Style='{StaticResource DarkCombo}'/>
                    </StackPanel>
                    <Button x:Name='BtnSavePreset' Grid.Column='1' Style='{StaticResource GhostButton}' Content='保存当前' VerticalAlignment='Bottom' Height='34' Margin='0,0,6,0'/>
                    <Button x:Name='BtnDelPreset' Grid.Column='2' Style='{StaticResource GhostButton}' Content='删除' VerticalAlignment='Bottom' Height='34'/>
                  </Grid>
                </StackPanel>
              </Border>

              <!-- Quick Display Options Card -->
              <Border Style='{StaticResource GlassCard}'>
                <StackPanel>
                  <TextBlock Text='快捷启动参数' Foreground='{StaticResource TextPrimary}' FontSize='14.5' FontWeight='SemiBold' Margin='0,0,0,10'/>
                  <Grid>
                    <Grid.ColumnDefinitions>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='1.3*'/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column='0' Margin='0,0,12,0'>
                      <TextBlock Text='窗口分辨率' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <ComboBox x:Name='HomeResCombo' Style='{StaticResource DarkCombo}' IsEditable='True'/>
                    </StackPanel>
                    <StackPanel Grid.Column='1' Margin='0,0,12,0'>
                      <TextBlock Text='渲染画质' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <ComboBox x:Name='HomeQualityCombo' Style='{StaticResource DarkCombo}'/>
                    </StackPanel>
                    <StackPanel Grid.Column='2' VerticalAlignment='Bottom' Margin='6,0,0,4'>
                      <CheckBox x:Name='HomeSoundCheck' Style='{StaticResource DarkCheck}' Content='启用游戏声音 (FMOD)' Margin='0,0,0,6'/>
                      <CheckBox x:Name='HomeAutoLoginCheck' Style='{StaticResource DarkCheck}' Content='自动登录（仅本机调试）'/>
                    </StackPanel>
                  </Grid>
                </StackPanel>
              </Border>
            </StackPanel>
          </ScrollViewer>

          <!-- PAGE 1: SETTINGS -->
          <ScrollViewer x:Name='PageSettings' Visibility='Collapsed' VerticalScrollBarVisibility='Auto'>
            <StackPanel>
              <TextBlock Text='游戏与画质设置' Foreground='{StaticResource TextPrimary}' FontSize='20' FontWeight='Bold' Margin='0,0,0,12'/>
              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,14'>
                <StackPanel>
                  <TextBlock Text='War Thunder 2.63.0.47 客户端路径' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold' Margin='0,0,0,8'/>
                  <Grid Margin='0,0,0,8'>
                    <Grid.ColumnDefinitions>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='Auto'/>
                      <ColumnDefinition Width='Auto'/>
                    </Grid.ColumnDefinitions>
                    <TextBox x:Name='SetAcesPath' Grid.Column='0' Style='{StaticResource DarkTextBox}' Margin='0,0,8,0'/>
                    <Button x:Name='BtnBrowseAces' Grid.Column='1' Style='{StaticResource GhostButton}' Content='浏览…' Margin='0,0,6,0' Height='34'/>
                    <Button x:Name='BtnAutoDetect' Grid.Column='2' Style='{StaticResource GhostButton}' Content='自动探测' Height='34'/>
                  </Grid>
                  <TextBlock x:Name='SetAcesHashText' Text='SHA-256: 等待校验…' Foreground='{StaticResource TextSecondary}' FontSize='11.5' FontFamily='Cascadia Code, Consolas, monospace' TextWrapping='Wrap'/>
                </StackPanel>
              </Border>

              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,14'>
                <StackPanel>
                  <TextBlock Text='画面与启动选项' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold' Margin='0,0,0,10'/>
                  <Grid Margin='0,0,0,12'>
                    <Grid.ColumnDefinitions>
                      <ColumnDefinition Width='*'/>
                      <ColumnDefinition Width='*'/>
                    </Grid.ColumnDefinitions>
                    <StackPanel Grid.Column='0' Margin='0,0,12,0'>
                      <TextBlock Text='窗口分辨率（支持自定义 WxH）' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <ComboBox x:Name='SetResCombo' Style='{StaticResource DarkCombo}' IsEditable='True'/>
                    </StackPanel>
                    <StackPanel Grid.Column='1'>
                      <TextBlock Text='渲染画质档位' Foreground='{StaticResource TextMuted}' FontSize='11.5' Margin='0,0,0,4'/>
                      <ComboBox x:Name='SetQualityCombo' Style='{StaticResource DarkCombo}'/>
                    </StackPanel>
                  </Grid>
                  <CheckBox x:Name='SetSoundCheck' Style='{StaticResource DarkCheck}' Content='启用游戏声音 (FMOD)' Margin='0,0,0,8'/>
                  <CheckBox x:Name='SetAutoLoginCheck' Style='{StaticResource DarkCheck}' Content='启动后自动提交登录' Margin='0,0,0,8'/>
                  <CheckBox x:Name='SetSkipHashCheck' Style='{StaticResource DarkCheck}' Content='跳过 aces.exe SHA-256 指纹校验（仅调试用，不推荐）' Foreground='{StaticResource Warning}'/>
                </StackPanel>
              </Border>

              <Border Style='{StaticResource GlassCard}'>
                <StackPanel>
                  <TextBlock Text='防升级提示' Foreground='{StaticResource TextPrimary}' FontSize='13.5' FontWeight='SemiBold' Margin='0,0,0,4'/>
                  <TextBlock Text='请勿双击官方 launcher.exe 更新客户端，以免版本高于 2.63.0.47 导致无法与服务端通信。通过本启动器直接拉起 win64\aces.exe 不会触发自动更新。' Foreground='{StaticResource TextSecondary}' FontSize='12.5' TextWrapping='Wrap'/>
                </StackPanel>
              </Border>
            </StackPanel>
          </ScrollViewer>

          <!-- PAGE 2: HEALTH -->
          <ScrollViewer x:Name='PageHealth' Visibility='Collapsed' VerticalScrollBarVisibility='Auto'>
            <StackPanel>
              <DockPanel Margin='0,0,0,12'>
                <Button x:Name='BtnRecheck' DockPanel.Dock='Right' Style='{StaticResource GhostButton}' Content='重新体检'/>
                <TextBlock Text='环境自检与诊断' Foreground='{StaticResource TextPrimary}' FontSize='20' FontWeight='Bold' VerticalAlignment='Center'/>
              </DockPanel>

              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,10'>
                <DockPanel>
                  <TextBlock x:Name='ChkAcesStatus' DockPanel.Dock='Right' Text='检测中' FontSize='13' FontWeight='SemiBold' Foreground='{StaticResource TextSecondary}' VerticalAlignment='Center'/>
                  <Ellipse x:Name='ChkAcesDot' DockPanel.Dock='Left' Width='10' Height='10' Fill='#64748B' Margin='0,0,12,0' VerticalAlignment='Center'/>
                  <StackPanel>
                    <TextBlock Text='1. 官方原版客户端 (aces.exe 2.63.0.47)' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold'/>
                    <TextBlock x:Name='ChkAcesDetail' Text='核验路径与 SHA-256 指纹…' Foreground='{StaticResource TextSecondary}' FontSize='12' Margin='0,2,0,0' TextWrapping='Wrap'/>
                  </StackPanel>
                </DockPanel>
              </Border>

              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,10'>
                <DockPanel>
                  <TextBlock x:Name='ChkBundleStatus' DockPanel.Dock='Right' Text='检测中' FontSize='13' FontWeight='SemiBold' Foreground='{StaticResource TextSecondary}' VerticalAlignment='Center'/>
                  <Ellipse x:Name='ChkBundleDot' DockPanel.Dock='Left' Width='10' Height='10' Fill='#64748B' Margin='0,0,12,0' VerticalAlignment='Center'/>
                  <StackPanel>
                    <TextBlock Text='2. 启动器组件与公钥证书完整性' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold'/>
                    <TextBlock x:Name='ChkBundleDetail' Text='核验 wt_aces_launcher.exe、wt_aces_headless.dll、ca.pem、RSA 公钥…' Foreground='{StaticResource TextSecondary}' FontSize='12' Margin='0,2,0,0' TextWrapping='Wrap'/>
                  </StackPanel>
                </DockPanel>
              </Border>

              <Border Style='{StaticResource GlassCard}' Margin='0,0,0,10'>
                <DockPanel>
                  <TextBlock x:Name='ChkServerStatus' DockPanel.Dock='Right' Text='未测速' FontSize='13' FontWeight='SemiBold' Foreground='{StaticResource TextSecondary}' VerticalAlignment='Center'/>
                  <Ellipse x:Name='ChkServerDot' DockPanel.Dock='Left' Width='10' Height='10' Fill='#64748B' Margin='0,0,12,0' VerticalAlignment='Center'/>
                  <StackPanel>
                    <TextBlock Text='3. 目标服务器连通性 (43173 / 443 / 7853)' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold'/>
                    <TextBlock x:Name='ChkServerDetail' Text='点击“重新体检”或“测试连接”检测延迟与端口状态。' Foreground='{StaticResource TextSecondary}' FontSize='12' Margin='0,2,0,0' TextWrapping='Wrap'/>
                  </StackPanel>
                </DockPanel>
              </Border>

              <Border Style='{StaticResource GlassCard}'>
                <DockPanel>
                  <TextBlock x:Name='ChkRuntimeStatus' DockPanel.Dock='Right' Text='检测中' FontSize='13' FontWeight='SemiBold' Foreground='{StaticResource TextSecondary}' VerticalAlignment='Center'/>
                  <Ellipse x:Name='ChkRuntimeDot' DockPanel.Dock='Left' Width='10' Height='10' Fill='#64748B' Margin='0,0,12,0' VerticalAlignment='Center'/>
                  <StackPanel>
                    <TextBlock Text='4. 隔离运行目录与沙箱写权限' Foreground='{StaticResource TextPrimary}' FontSize='14' FontWeight='SemiBold'/>
                    <TextBlock x:Name='ChkRuntimeDetail' Text='检查 runtime\client-gui 目录是否可写…' Foreground='{StaticResource TextSecondary}' FontSize='12' Margin='0,2,0,0' TextWrapping='Wrap'/>
                  </StackPanel>
                </DockPanel>
              </Border>
            </StackPanel>
          </ScrollViewer>

          <!-- PAGE 3: LOGS -->
          <Grid x:Name='PageLogs' Visibility='Collapsed'>
            <Grid.RowDefinitions>
              <RowDefinition Height='Auto'/>
              <RowDefinition Height='*'/>
            </Grid.RowDefinitions>
            <DockPanel Grid.Row='0' Margin='0,0,0,10'>
              <StackPanel DockPanel.Dock='Right' Orientation='Horizontal'>
                <Button x:Name='BtnOpenRuntime' Style='{StaticResource GhostButton}' Content='运行目录' Margin='0,0,6,0'/>
                <Button x:Name='BtnOpenGameLogs' Style='{StaticResource GhostButton}' Content='游戏日志' Margin='0,0,6,0'/>
                <Button x:Name='BtnCopyLogs' Style='{StaticResource GhostButton}' Content='复制' Margin='0,0,6,0'/>
                <Button x:Name='BtnClearLogs' Style='{StaticResource GhostButton}' Content='清空'/>
              </StackPanel>
              <TextBlock Text='运行日志与目录' Foreground='{StaticResource TextPrimary}' FontSize='20' FontWeight='Bold' VerticalAlignment='Center'/>
            </DockPanel>
            <Border Grid.Row='1' Style='{StaticResource GlassCard}' Padding='10'>
              <TextBox x:Name='LogTextBox'
                       IsReadOnly='True'
                       Background='Transparent'
                       BorderThickness='0'
                       Foreground='#CBD5E1'
                       FontFamily='Cascadia Code, Consolas, monospace'
                       FontSize='12'
                       TextWrapping='Wrap'
                       VerticalScrollBarVisibility='Auto'
                       AcceptsReturn='True'/>
            </Border>
          </Grid>
        </Grid>

        <!-- Bottom Fixed Launch Dock -->
        <Border Grid.Row='2' Background='#EC0F1520' BorderBrush='{StaticResource BorderGlass}' BorderThickness='0,1,0,0' Padding='22,0'>
          <DockPanel LastChildFill='True'>
            <StackPanel DockPanel.Dock='Right' Orientation='Horizontal' VerticalAlignment='Center'>
              <Button x:Name='BtnDockPing' Style='{StaticResource GhostButton}' Content='测试连接' Height='40' Padding='16,0' Margin='0,0,10,0'/>
              <Button x:Name='BtnDockLaunch' Style='{StaticResource PrimaryButton}' Content='启动联机客户端' Height='42' MinWidth='166'/>
            </StackPanel>
            <StackPanel Orientation='Horizontal' VerticalAlignment='Center'>
              <Ellipse x:Name='DockDot' Width='10' Height='10' Fill='#64748B' Margin='0,0,10,0' VerticalAlignment='Center'/>
              <StackPanel VerticalAlignment='Center'>
                <TextBlock x:Name='DockSummaryText' Text='就绪' Foreground='{StaticResource TextPrimary}' FontSize='13.5' FontWeight='SemiBold'/>
                <TextBlock x:Name='DockSubText' Text='127.0.0.1:43173 · 1280x720 · medium' Foreground='{StaticResource TextMuted}' FontSize='11.5' FontFamily='Cascadia Code, Consolas, monospace'/>
              </StackPanel>
            </StackPanel>
          </DockPanel>
        </Border>
      </Grid>
    </Grid>
  </Border>
</Window>";
        }

        public int Run()
        {
            Application app = new Application();
            _win = (Window)XamlReader.Parse(BuildWindowXaml());
            BindControls();
            PopulateDropdowns();
            SyncPrefsToUi();
            WireEvents();
            SelectNav(0);

            AppendLog("启动器根目录: " + _launcherRoot);
            AppendLog("运行沙箱目录: " + _clientRuntimeDir);

            if (_smokeTest)
            {
                _win.ShowInTaskbar = false;
                _win.Opacity = 1.0;
                _win.Left = -2000;
                _win.Top = -2000;
                _win.Show();
                RunLocalChecksSync();
                _win.UpdateLayout();

                if (!string.IsNullOrEmpty(_screenshotPath))
                {
                    RenderWindowToPng(_win, _screenshotPath);
                }

                Dictionary<string, object> report = new Dictionary<string, object>();
                report["ok"] = (_lastBundleOk && _lastRuntimeOk);
                report["launcher_root"] = _launcherRoot;
                report["aces_path"] = _prefs.aces_path ?? "";
                report["aces_sha256"] = _lastAcesSha ?? "";
                report["aces_ok"] = _lastAcesOk;
                report["bundle_ok"] = _lastBundleOk;
                report["runtime_ok"] = _lastRuntimeOk;
                report["screenshot"] = _screenshotPath;
                Console.WriteLine(_json.Serialize(report));
                _win.Close();
                return 0;
            }

            _win.Loaded += delegate
            {
                RunHealthChecksAsync(false);
            };
            _win.Closing += delegate
            {
                _isShuttingDown = true;
                SyncUiToPrefs();
                SavePrefs();
            };

            app.Run(_win);
            return 0;
        }

        private static void RenderWindowToPng(Window win, string path)
        {
            string dir = Path.GetDirectoryName(Path.GetFullPath(path));
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            int w = Math.Max(1, (int)Math.Ceiling(win.ActualWidth > 0 ? win.ActualWidth : win.Width));
            int h = Math.Max(1, (int)Math.Ceiling(win.ActualHeight > 0 ? win.ActualHeight : win.Height));
            win.Measure(new Size(w, h));
            win.Arrange(new Rect(0, 0, w, h));
            win.UpdateLayout();
            RenderTargetBitmap rtb = new RenderTargetBitmap(w, h, 96, 96, PixelFormats.Pbgra32);
            rtb.Render(win);
            PngBitmapEncoder enc = new PngBitmapEncoder();
            enc.Frames.Add(BitmapFrame.Create(rtb));
            using (FileStream fs = new FileStream(path, FileMode.Create, FileAccess.Write))
            {
                enc.Save(fs);
            }
        }

        private void BindControls()
        {
            _navButtons = new Button[]
            {
                (Button)_win.FindName("NavHome"),
                (Button)_win.FindName("NavSettings"),
                (Button)_win.FindName("NavHealth"),
                (Button)_win.FindName("NavLogs")
            };
            _pages = new UIElement[]
            {
                (UIElement)_win.FindName("PageHome"),
                (UIElement)_win.FindName("PageSettings"),
                (UIElement)_win.FindName("PageHealth"),
                (UIElement)_win.FindName("PageLogs")
            };

            _heroVersionText = (TextBlock)_win.FindName("HeroVersionText");
            _heroStatusText = (TextBlock)_win.FindName("HeroStatusText");
            _heroStatusPill = (Border)_win.FindName("HeroStatusPill");
            _heroStatusPillText = (TextBlock)_win.FindName("HeroStatusPillText");
            _heroServerText = (TextBlock)_win.FindName("HeroServerText");
            _heroHashShortText = (TextBlock)_win.FindName("HeroHashShortText");

            _homeServerIp = (TextBox)_win.FindName("HomeServerIp");
            _homePubCfgPort = (TextBox)_win.FindName("HomePubCfgPort");
            _presetCombo = (ComboBox)_win.FindName("PresetCombo");
            _homePingText = (TextBlock)_win.FindName("HomePingText");
            _homePingDot = (Ellipse)_win.FindName("HomePingDot");
            _homeResCombo = (ComboBox)_win.FindName("HomeResCombo");
            _homeQualityCombo = (ComboBox)_win.FindName("HomeQualityCombo");
            _homeSoundCheck = (CheckBox)_win.FindName("HomeSoundCheck");
            _homeAutoLoginCheck = (CheckBox)_win.FindName("HomeAutoLoginCheck");

            _setAcesPath = (TextBox)_win.FindName("SetAcesPath");
            _setAcesHashText = (TextBlock)_win.FindName("SetAcesHashText");
            _setResCombo = (ComboBox)_win.FindName("SetResCombo");
            _setQualityCombo = (ComboBox)_win.FindName("SetQualityCombo");
            _setSoundCheck = (CheckBox)_win.FindName("SetSoundCheck");
            _setAutoLoginCheck = (CheckBox)_win.FindName("SetAutoLoginCheck");
            _setSkipHashCheck = (CheckBox)_win.FindName("SetSkipHashCheck");

            _chkAcesStatus = (TextBlock)_win.FindName("ChkAcesStatus");
            _chkAcesDetail = (TextBlock)_win.FindName("ChkAcesDetail");
            _chkAcesDot = (Ellipse)_win.FindName("ChkAcesDot");
            _chkBundleStatus = (TextBlock)_win.FindName("ChkBundleStatus");
            _chkBundleDetail = (TextBlock)_win.FindName("ChkBundleDetail");
            _chkBundleDot = (Ellipse)_win.FindName("ChkBundleDot");
            _chkServerStatus = (TextBlock)_win.FindName("ChkServerStatus");
            _chkServerDetail = (TextBlock)_win.FindName("ChkServerDetail");
            _chkServerDot = (Ellipse)_win.FindName("ChkServerDot");
            _chkRuntimeStatus = (TextBlock)_win.FindName("ChkRuntimeStatus");
            _chkRuntimeDetail = (TextBlock)_win.FindName("ChkRuntimeDetail");
            _chkRuntimeDot = (Ellipse)_win.FindName("ChkRuntimeDot");

            _logTextBox = (TextBox)_win.FindName("LogTextBox");
            _dockSummaryText = (TextBlock)_win.FindName("DockSummaryText");
            _dockSubText = (TextBlock)_win.FindName("DockSubText");
            _dockLaunchBtn = (Button)_win.FindName("BtnDockLaunch");
            _dockDot = (Ellipse)_win.FindName("DockDot");
        }

        private void PopulateDropdowns()
        {
            string[] resolutions = new string[] { "1280x720", "1600x900", "1920x1080", "2560x1440" };
            string[] qualities = new string[] { "ultralow", "low", "medium", "high" };
            _homeResCombo.Items.Clear();
            _setResCombo.Items.Clear();
            for (int i = 0; i < resolutions.Length; i++)
            {
                _homeResCombo.Items.Add(resolutions[i]);
                _setResCombo.Items.Add(resolutions[i]);
            }
            _homeQualityCombo.Items.Clear();
            _setQualityCombo.Items.Clear();
            for (int i = 0; i < qualities.Length; i++)
            {
                _homeQualityCombo.Items.Add(qualities[i]);
                _setQualityCombo.Items.Add(qualities[i]);
            }
            RefreshPresetCombo();
        }

        private void RefreshPresetCombo()
        {
            _syncingUi = true;
            _presetCombo.Items.Clear();
            int matchIdx = -1;
            for (int i = 0; i < _prefs.presets.Count; i++)
            {
                ServerPreset sp = _prefs.presets[i];
                _presetCombo.Items.Add(string.Format("{0}  —  {1}:{2}", sp.name, sp.ip, sp.port));
                if (sp.ip == _prefs.server_ip && sp.port == _prefs.pubcfg_port)
                    matchIdx = i;
            }
            if (matchIdx >= 0) _presetCombo.SelectedIndex = matchIdx;
            else if (_presetCombo.Items.Count > 0) _presetCombo.SelectedIndex = 0;
            _syncingUi = false;
        }

        private void SyncPrefsToUi()
        {
            _syncingUi = true;
            _homeServerIp.Text = _prefs.server_ip;
            _homePubCfgPort.Text = _prefs.pubcfg_port.ToString();
            _homeResCombo.Text = _prefs.resolution;
            _setResCombo.Text = _prefs.resolution;
            _homeQualityCombo.SelectedItem = _prefs.quality;
            if (_homeQualityCombo.SelectedItem == null) _homeQualityCombo.SelectedItem = "medium";
            _setQualityCombo.SelectedItem = _prefs.quality;
            if (_setQualityCombo.SelectedItem == null) _setQualityCombo.SelectedItem = "medium";
            _homeSoundCheck.IsChecked = _prefs.sound;
            _setSoundCheck.IsChecked = _prefs.sound;
            _homeAutoLoginCheck.IsChecked = _prefs.auto_login;
            _setAutoLoginCheck.IsChecked = _prefs.auto_login;
            _setSkipHashCheck.IsChecked = _prefs.skip_hash_check;
            _setAcesPath.Text = _prefs.aces_path ?? "";
            for (int i = 0; i < _prefs.presets.Count; i++)
            {
                if (_prefs.presets[i].ip == _prefs.server_ip && _prefs.presets[i].port == _prefs.pubcfg_port)
                {
                    _presetCombo.SelectedIndex = i;
                    break;
                }
            }
            _syncingUi = false;
            UpdateSummaryLabels();
        }

        private void SyncUiToPrefs()
        {
            if (_syncingUi) return;
            _prefs.server_ip = (_homeServerIp.Text ?? "").Trim();
            if (string.IsNullOrEmpty(_prefs.server_ip)) _prefs.server_ip = "127.0.0.1";
            int port;
            if (int.TryParse((_homePubCfgPort.Text ?? "").Trim(), out port) && port > 0 && port <= 65535)
                _prefs.pubcfg_port = port;
            else
                _prefs.pubcfg_port = 43173;
            _prefs.aces_path = (_setAcesPath.Text ?? "").Trim();
            string res = _navIndex == 1 ? _setResCombo.Text : _homeResCombo.Text;
            _prefs.resolution = string.IsNullOrEmpty(res) ? "1280x720" : res.Trim();
            string qual = _navIndex == 1 ? (_setQualityCombo.SelectedItem as string) : (_homeQualityCombo.SelectedItem as string);
            _prefs.quality = string.IsNullOrEmpty(qual) ? "medium" : qual;
            _prefs.sound = _navIndex == 1 ? (_setSoundCheck.IsChecked == true) : (_homeSoundCheck.IsChecked == true);
            _prefs.auto_login = _navIndex == 1 ? (_setAutoLoginCheck.IsChecked == true) : (_homeAutoLoginCheck.IsChecked == true);
            _prefs.skip_hash_check = (_setSkipHashCheck.IsChecked == true);
            UpdateSummaryLabels();
        }

        private void UpdateSummaryLabels()
        {
            string addr = string.Format("{0}:{1}", _prefs.server_ip, _prefs.pubcfg_port);
            _heroServerText.Text = addr;
            _dockSubText.Text = string.Format("{0} · {1} · {2} · {3}",
                addr,
                _prefs.resolution,
                _prefs.quality,
                _prefs.sound ? "有声" : "静音");
        }

        private void SelectNav(int index)
        {
            _navIndex = index;
            string[] titles = new string[]
            {
                "主页 · 联机启动",
                "游戏与画质设置",
                "环境自检与诊断",
                "运行日志与目录"
            };
            TextBlock bc = (TextBlock)_win.FindName("HeaderBreadcrumb");
            bc.Text = titles[index];
            for (int i = 0; i < _pages.Length; i++)
            {
                _pages[i].Visibility = (i == index) ? Visibility.Visible : Visibility.Collapsed;
                if (i == index)
                {
                    _navButtons[i].Background = BrushArgb(0x28, 0x38, 0xBD, 0xF8);
                    _navButtons[i].Foreground = BrushHex("#7DD3FC");
                    _navButtons[i].FontWeight = FontWeights.SemiBold;
                }
                else
                {
                    _navButtons[i].Background = Brushes.Transparent;
                    _navButtons[i].Foreground = BrushHex("#94A3B8");
                    _navButtons[i].FontWeight = FontWeights.Normal;
                }
            }
            if (index == 1) SyncPrefsToUi();
            if (index == 0) SyncPrefsToUi();
        }

        private void WireEvents()
        {
            FrameworkElement titleBar = (FrameworkElement)_win.FindName("TitleBar");
            FrameworkElement sideDrag = (FrameworkElement)_win.FindName("SidebarDrag");
            MouseButtonEventHandler drag = delegate(object s, MouseButtonEventArgs e)
            {
                if (e.LeftButton == MouseButtonState.Pressed) _win.DragMove();
            };
            titleBar.MouseLeftButtonDown += drag;
            sideDrag.MouseLeftButtonDown += drag;

            ((Button)_win.FindName("BtnMin")).Click += delegate { _win.WindowState = WindowState.Minimized; };
            ((Button)_win.FindName("BtnClose")).Click += delegate { _win.Close(); };

            for (int i = 0; i < _navButtons.Length; i++)
            {
                int captured = i;
                _navButtons[i].Click += delegate
                {
                    SyncUiToPrefs();
                    SavePrefs();
                    SelectNav(captured);
                };
            }

            _homeServerIp.TextChanged += delegate { SyncUiToPrefs(); };
            _homePubCfgPort.TextChanged += delegate { SyncUiToPrefs(); };
            _homeResCombo.SelectionChanged += delegate { if (!_syncingUi) { _setResCombo.Text = _homeResCombo.SelectedItem as string; SyncUiToPrefs(); } };
            _homeQualityCombo.SelectionChanged += delegate { if (!_syncingUi) { _setQualityCombo.SelectedItem = _homeQualityCombo.SelectedItem; SyncUiToPrefs(); } };
            _homeSoundCheck.Checked += delegate { if (!_syncingUi) { _setSoundCheck.IsChecked = true; SyncUiToPrefs(); } };
            _homeSoundCheck.Unchecked += delegate { if (!_syncingUi) { _setSoundCheck.IsChecked = false; SyncUiToPrefs(); } };
            _homeAutoLoginCheck.Checked += delegate { if (!_syncingUi) { _setAutoLoginCheck.IsChecked = true; SyncUiToPrefs(); } };
            _homeAutoLoginCheck.Unchecked += delegate { if (!_syncingUi) { _setAutoLoginCheck.IsChecked = false; SyncUiToPrefs(); } };

            _setResCombo.SelectionChanged += delegate { if (!_syncingUi) { _homeResCombo.Text = _setResCombo.SelectedItem as string; SyncUiToPrefs(); } };
            _setQualityCombo.SelectionChanged += delegate { if (!_syncingUi) { _homeQualityCombo.SelectedItem = _setQualityCombo.SelectedItem; SyncUiToPrefs(); } };
            _setSoundCheck.Checked += delegate { if (!_syncingUi) { _homeSoundCheck.IsChecked = true; SyncUiToPrefs(); } };
            _setSoundCheck.Unchecked += delegate { if (!_syncingUi) { _homeSoundCheck.IsChecked = false; SyncUiToPrefs(); } };
            _setAutoLoginCheck.Checked += delegate { if (!_syncingUi) { _homeAutoLoginCheck.IsChecked = true; SyncUiToPrefs(); } };
            _setAutoLoginCheck.Unchecked += delegate { if (!_syncingUi) { _homeAutoLoginCheck.IsChecked = false; SyncUiToPrefs(); } };
            _setSkipHashCheck.Checked += delegate { SyncUiToPrefs(); ApplyHealthToUi(null); };
            _setSkipHashCheck.Unchecked += delegate { SyncUiToPrefs(); RunHealthChecksAsync(false); };

            _presetCombo.SelectionChanged += delegate
            {
                if (_syncingUi) return;
                int idx = _presetCombo.SelectedIndex;
                if (idx >= 0 && idx < _prefs.presets.Count)
                {
                    ServerPreset sp = _prefs.presets[idx];
                    _homeServerIp.Text = sp.ip;
                    _homePubCfgPort.Text = sp.port.ToString();
                    SyncUiToPrefs();
                    SavePrefs();
                }
            };

            ((Button)_win.FindName("BtnSavePreset")).Click += delegate
            {
                SyncUiToPrefs();
                string ip = _prefs.server_ip;
                int port = _prefs.pubcfg_port;
                bool found = false;
                for (int i = 0; i < _prefs.presets.Count; i++)
                {
                    if (_prefs.presets[i].ip == ip && _prefs.presets[i].port == port)
                    {
                        found = true;
                        break;
                    }
                }
                if (!found)
                {
                    ServerPreset sp = new ServerPreset();
                    sp.name = string.Format("服务器 {0}", ip);
                    sp.ip = ip;
                    sp.port = port;
                    _prefs.presets.Add(sp);
                    RefreshPresetCombo();
                    _presetCombo.SelectedIndex = _prefs.presets.Count - 1;
                    SavePrefs();
                    AppendLog("已保存服务器预设: " + ip + ":" + port);
                }
            };

            ((Button)_win.FindName("BtnDelPreset")).Click += delegate
            {
                int idx = _presetCombo.SelectedIndex;
                if (idx >= 0 && idx < _prefs.presets.Count && _prefs.presets.Count > 1)
                {
                    ServerPreset removed = _prefs.presets[idx];
                    _prefs.presets.RemoveAt(idx);
                    RefreshPresetCombo();
                    SavePrefs();
                    AppendLog("已删除服务器预设: " + removed.ip);
                }
            };

            ((Button)_win.FindName("BtnBrowseAces")).Click += delegate
            {
                OpenFileDialog dlg = new OpenFileDialog();
                dlg.Filter = "War Thunder Executable (aces.exe)|aces.exe|Executable (*.exe)|*.exe";
                dlg.Title = "选择官方未修改版 War Thunder 2.63.0.47 的 win64\\aces.exe";
                if (dlg.ShowDialog() == true)
                {
                    _setAcesPath.Text = dlg.FileName;
                    _lastAcesShaPath = "";
                    SyncUiToPrefs();
                    SavePrefs();
                    RunHealthChecksAsync(false);
                }
            };

            ((Button)_win.FindName("BtnAutoDetect")).Click += delegate
            {
                string found = AutoDetectAcesPath();
                if (!string.IsNullOrEmpty(found))
                {
                    _setAcesPath.Text = found;
                    _lastAcesShaPath = "";
                    SyncUiToPrefs();
                    SavePrefs();
                    AppendLog("已自动探测到 aces.exe: " + found);
                    RunHealthChecksAsync(false);
                }
                else
                {
                    MessageBox.Show("未能自动找到 win64\\aces.exe，请点击“浏览…”手动选择。", "未找到客户端", MessageBoxButton.OK, MessageBoxImage.Information);
                }
            };

            ((Button)_win.FindName("BtnHomePing")).Click += delegate { SyncUiToPrefs(); SavePrefs(); RunHealthChecksAsync(true); };
            ((Button)_win.FindName("BtnDockPing")).Click += delegate { SyncUiToPrefs(); SavePrefs(); RunHealthChecksAsync(true); };
            ((Button)_win.FindName("BtnRecheck")).Click += delegate { SyncUiToPrefs(); SavePrefs(); RunHealthChecksAsync(true); };

            ((Button)_win.FindName("BtnOpenRuntime")).Click += delegate { OpenFolder(_clientRuntimeDir); };
            ((Button)_win.FindName("BtnOpenGameLogs")).Click += delegate { OpenFolder(Path.Combine(_clientRuntimeDir, "game_logs")); };
            ((Button)_win.FindName("BtnCopyLogs")).Click += delegate
            {
                try { Clipboard.SetText(_logTextBox.Text ?? ""); } catch { }
            };
            ((Button)_win.FindName("BtnClearLogs")).Click += delegate
            {
                lock (_logLock) { _logBuffer.Clear(); }
                _logTextBox.Text = "";
            };

            _dockLaunchBtn.Click += delegate
            {
                if (_activeProc != null && !_activeProc.HasExited)
                {
                    StopActiveClientGracefully();
                }
                else
                {
                    LaunchClient();
                }
            };
        }

        private void OpenFolder(string path)
        {
            try
            {
                Directory.CreateDirectory(path);
                Process.Start("explorer.exe", "\"" + path + "\"");
            }
            catch (Exception ex)
            {
                AppendLog("[WARN] 打开目录失败: " + ex.Message);
            }
        }

        private void AppendLog(string line)
        {
            string entry = string.Format("[{0}] {1}", DateTime.Now.ToString("HH:mm:ss"), line);
            lock (_logLock)
            {
                _logBuffer.AppendLine(entry);
                if (_logBuffer.Length > 200000)
                {
                    _logBuffer.Remove(0, 60000);
                }
            }
            if (_win != null && _logTextBox != null && !_isShuttingDown)
            {
                _win.Dispatcher.BeginInvoke(new Action(delegate
                {
                    lock (_logLock)
                    {
                        _logTextBox.Text = _logBuffer.ToString();
                    }
                    _logTextBox.ScrollToEnd();
                }));
            }
        }

        private HealthCheckResult EvaluateLocalChecks()
        {
            HealthCheckResult r = new HealthCheckResult();

            // 1. aces.exe & SHA-256
            string aces = _prefs.aces_path ?? "";
            if (string.IsNullOrEmpty(aces) || !File.Exists(aces))
            {
                r.acesOk = false;
                r.acesMsg = "未找到 win64\\aces.exe，请前往“游戏与画质设置”指定路径。";
                r.acesSha = "";
            }
            else
            {
                try
                {
                    string sha = (_lastAcesShaPath == aces && !string.IsNullOrEmpty(_lastAcesSha))
                        ? _lastAcesSha
                        : ComputeSha256(aces);
                    _lastAcesSha = sha;
                    _lastAcesShaPath = aces;
                    r.acesSha = sha;
                    if (string.Equals(sha, Program.ExpectedAcesSha256, StringComparison.OrdinalIgnoreCase))
                    {
                        r.acesOk = true;
                        r.acesMsg = "已验证为官方未修改版 2.63.0.47 (" + aces + ")";
                    }
                    else
                    {
                        r.acesOk = _prefs.skip_hash_check;
                        r.acesMsg = "SHA-256 不匹配！实际 " + sha.Substring(0, 16) + "…（期望 " + Program.ExpectedAcesSha256.Substring(0, 16) + "…）";
                    }
                }
                catch (Exception ex)
                {
                    r.acesOk = false;
                    r.acesMsg = "读取校验失败: " + ex.Message;
                }
            }

            // 2. Launcher bundle components
            string[] reqFiles = new string[]
            {
                GetBuildFile(_launcherRoot, "build", "wt_aces_launcher.exe"),
                GetBuildFile(_launcherRoot, "build", "wt_aces_headless.dll"),
                GetBuildFile(_launcherRoot, "lobby", "data", "certs", "ca.pem"),
                GetBuildFile(_launcherRoot, "lobby", "data", "certs", "test-rsa-public.der"),
                GetBuildFile(_launcherRoot, "lobby", "data", "certs", "test-rsa-public.pem")
            };
            List<string> missing = new List<string>();
            for (int i = 0; i < reqFiles.Length; i++)
            {
                if (!File.Exists(reqFiles[i])) missing.Add(Path.GetFileName(reqFiles[i]));
            }
            if (missing.Count == 0)
            {
                r.bundleOk = true;
                r.bundleMsg = "全部核心组件与公共验签公钥完整 (" + _launcherRoot + ")";
            }
            else
            {
                r.bundleOk = false;
                r.bundleMsg = "缺少组件: " + string.Join(", ", missing.ToArray());
            }

            // 3. Isolated runtime dir writable
            try
            {
                Directory.CreateDirectory(_clientRuntimeDir);
                string probe = Path.Combine(_clientRuntimeDir, ".write_test");
                File.WriteAllText(probe, "ok", Encoding.UTF8);
                File.Delete(probe);
                r.runtimeOk = true;
                r.runtimeMsg = "隔离沙箱可写: " + _clientRuntimeDir;
            }
            catch (Exception ex)
            {
                r.runtimeOk = false;
                r.runtimeMsg = "沙箱目录不可写: " + ex.Message;
            }

            return r;
        }

        private void ProbeServer(string ip, int pubcfgPort, HealthCheckResult r)
        {
            Stopwatch sw = Stopwatch.StartNew();
            bool httpOk = false;
            bool httpsOk = false;
            bool mgateOk = false;
            try
            {
                string url = string.Format("http://{0}:{1}/health", ip, pubcfgPort);
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
                req.Timeout = 2500;
                req.ReadWriteTimeout = 2500;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                {
                    httpOk = ((int)resp.StatusCode == 200);
                }
            }
            catch { }
            sw.Stop();
            r.rttMs = sw.ElapsedMilliseconds;
            httpsOk = ProbeTcpPort(ip, 443, 1500);
            mgateOk = ProbeTcpPort(ip, 7853, 1500);
            r.serverOk = (httpOk && httpsOk && mgateOk);
            r.serverMsg = string.Format("HTTP:{0} {1} · 443 {2} · 7853 {3} ({4} ms)",
                pubcfgPort,
                httpOk ? "通" : "不通",
                httpsOk ? "通" : "不通",
                mgateOk ? "通" : "不通",
                r.rttMs);
        }

        private static bool ProbeTcpPort(string host, int port, int timeoutMs)
        {
            try
            {
                using (TcpClient tc = new TcpClient())
                {
                    IAsyncResult ar = tc.BeginConnect(host, port, null, null);
                    bool ok = ar.AsyncWaitHandle.WaitOne(timeoutMs, false);
                    if (!ok) return false;
                    tc.EndConnect(ar);
                    return true;
                }
            }
            catch
            {
                return false;
            }
        }

        private void RunLocalChecksSync()
        {
            HealthCheckResult r = EvaluateLocalChecks();
            _lastAcesOk = r.acesOk;
            _lastBundleOk = r.bundleOk;
            _lastRuntimeOk = r.runtimeOk;
            ApplyHealthToUi(r);
        }

        private void RunHealthChecksAsync(bool pingServer)
        {
            string ip = _prefs.server_ip;
            int port = _prefs.pubcfg_port;
            if (pingServer)
            {
                _homePingText.Text = "测速中…";
                _homePingDot.Fill = BrushHex("#FBBF24");
                _chkServerStatus.Text = "测速中…";
            }
            ThreadPool.QueueUserWorkItem(delegate
            {
                HealthCheckResult r = EvaluateLocalChecks();
                if (pingServer)
                {
                    ProbeServer(ip, port, r);
                }
                if (_win != null && !_isShuttingDown)
                {
                    _win.Dispatcher.BeginInvoke(new Action(delegate
                    {
                        _lastAcesOk = r.acesOk;
                        _lastBundleOk = r.bundleOk;
                        _lastRuntimeOk = r.runtimeOk;
                        if (pingServer)
                        {
                            _lastServerOk = r.serverOk;
                            _lastServerStatusText = r.serverMsg;
                        }
                        ApplyHealthToUi(r, pingServer);
                    }));
                }
            });
        }

        private void ApplyHealthToUi(HealthCheckResult r, bool updatedServer = false)
        {
            if (r != null)
            {
                _chkAcesDot.Fill = BrushHex(r.acesOk ? "#34D399" : "#F87171");
                _chkAcesStatus.Text = r.acesOk ? "通过" : "异常";
                _chkAcesStatus.Foreground = BrushHex(r.acesOk ? "#34D399" : "#F87171");
                _chkAcesDetail.Text = r.acesMsg;

                _chkBundleDot.Fill = BrushHex(r.bundleOk ? "#34D399" : "#F87171");
                _chkBundleStatus.Text = r.bundleOk ? "完整" : "缺失";
                _chkBundleStatus.Foreground = BrushHex(r.bundleOk ? "#34D399" : "#F87171");
                _chkBundleDetail.Text = r.bundleMsg;

                _chkRuntimeDot.Fill = BrushHex(r.runtimeOk ? "#34D399" : "#F87171");
                _chkRuntimeStatus.Text = r.runtimeOk ? "正常" : "异常";
                _chkRuntimeStatus.Foreground = BrushHex(r.runtimeOk ? "#34D399" : "#F87171");
                _chkRuntimeDetail.Text = r.runtimeMsg;

                if (!string.IsNullOrEmpty(r.acesSha))
                {
                    _setAcesHashText.Text = "SHA-256: " + r.acesSha;
                    _heroHashShortText.Text = "SHA-256: " + r.acesSha.Substring(0, 16) + "…";
                }
                else
                {
                    _setAcesHashText.Text = "SHA-256: 未找到文件";
                    _heroHashShortText.Text = "SHA-256: 未找到";
                }

                if (updatedServer)
                {
                    _homePingDot.Fill = BrushHex(r.serverOk ? "#34D399" : "#F87171");
                    _homePingText.Text = r.serverOk ? ("已连通 " + r.rttMs + " ms") : "部分端口不通";
                    _homePingText.Foreground = BrushHex(r.serverOk ? "#34D399" : "#F87171");

                    _chkServerDot.Fill = BrushHex(r.serverOk ? "#34D399" : "#F87171");
                    _chkServerStatus.Text = r.serverOk ? "畅通" : "受阻";
                    _chkServerStatus.Foreground = BrushHex(r.serverOk ? "#34D399" : "#F87171");
                    _chkServerDetail.Text = r.serverMsg;
                    AppendLog("[测速] " + _prefs.server_ip + " -> " + r.serverMsg);
                }
            }

            bool ready = (_lastAcesOk && _lastBundleOk && _lastRuntimeOk);
            if (_activeProc != null && !_activeProc.HasExited)
            {
                _heroStatusPill.Background = BrushArgb(0x28, 0x38, 0xBD, 0xF8);
                _heroStatusPill.BorderBrush = BrushArgb(0x66, 0x38, 0xBD, 0xF8);
                _heroStatusPillText.Text = "运行中";
                _heroStatusPillText.Foreground = BrushHex("#38BDF8");
                _heroStatusText.Text = string.Format("客户端正在运行（PID {0}），关闭游戏或点击右下角优雅退出。", _activeChildPid > 0 ? _activeChildPid : _activeProc.Id);
                _dockDot.Fill = BrushHex("#38BDF8");
                _dockSummaryText.Text = "游戏运行中";
            }
            else if (ready)
            {
                _heroStatusPill.Background = BrushArgb(0x24, 0x34, 0xD3, 0x99);
                _heroStatusPill.BorderBrush = BrushArgb(0x55, 0x34, 0xD3, 0x99);
                _heroStatusPillText.Text = "就绪";
                _heroStatusPillText.Foreground = BrushHex("#34D399");
                _heroStatusText.Text = "官方原版 2.63.0.47 与启动组件均已就绪，点击“启动联机客户端”直接进入 3D 车库大厅。";
                _dockDot.Fill = BrushHex("#34D399");
                _dockSummaryText.Text = _lastServerOk ? "全部就绪 · 服务器畅通" : "本地就绪";
            }
            else
            {
                _heroStatusPill.Background = BrushArgb(0x24, 0xF8, 0x71, 0x71);
                _heroStatusPill.BorderBrush = BrushArgb(0x55, 0xF8, 0x71, 0x71);
                _heroStatusPillText.Text = "需要处理";
                _heroStatusPillText.Foreground = BrushHex("#F87171");
                _heroStatusText.Text = "请打开“环境自检与诊断”查看未通过项后再启动游戏。";
                _dockDot.Fill = BrushHex("#F87171");
                _dockSummaryText.Text = "存在异常项";
            }
        }

        private void PrepareClientSandbox()
        {
            Directory.CreateDirectory(_clientRuntimeDir);
            string acesDir = Path.GetDirectoryName(_prefs.aces_path);
            string gameRoot = Path.GetDirectoryName(acesDir);

            // 1. Merge official ca-bundle.crt + self-signed ca.pem into sandbox
            string origCa = Path.Combine(gameRoot, "ca-bundle.crt");
            string localCa = GetBuildFile(_launcherRoot, "lobby", "data", "certs", "ca.pem");
            string mergedCa = Path.Combine(_clientRuntimeDir, "ca-bundle.crt");
            byte[] baseBytes = File.Exists(origCa) ? File.ReadAllBytes(origCa) : new byte[0];
            byte[] caBytes = File.ReadAllBytes(localCa);
            byte[] merged = new byte[baseBytes.Length + 1 + caBytes.Length];
            if (baseBytes.Length > 0) Buffer.BlockCopy(baseBytes, 0, merged, 0, baseBytes.Length);
            merged[baseBytes.Length] = 10;
            Buffer.BlockCopy(caBytes, 0, merged, baseBytes.Length + 1, caBytes.Length);
            File.WriteAllBytes(mergedCa, merged);

            // 2. Seed clean default_global.blk & default_machine.blk on fresh sandbox
            string[] saveSubs = new string[] { @"user\Saves\last\production", @"user\Saves\150226579\production" };
            string defGlobal = GetBuildFile(_launcherRoot, "lobby", "data", "default_global.blk");
            string lastGlobal = Path.Combine(_clientRuntimeDir, @"user\Saves\last\production\global.blk");
            if (File.Exists(defGlobal) && !File.Exists(lastGlobal))
            {
                for (int i = 0; i < saveSubs.Length; i++)
                {
                    string d = Path.Combine(_clientRuntimeDir, saveSubs[i]);
                    Directory.CreateDirectory(d);
                    File.Copy(defGlobal, Path.Combine(d, "global.blk"), true);
                }
            }

            string defMachine = GetBuildFile(_launcherRoot, "lobby", "data", "default_machine.blk");
            string lastMachine = Path.Combine(_clientRuntimeDir, @"user\Saves\last\production\machine.blk");
            if (File.Exists(defMachine) && !File.Exists(lastMachine))
            {
                for (int i = 0; i < saveSubs.Length; i++)
                {
                    string d = Path.Combine(_clientRuntimeDir, saveSubs[i]);
                    Directory.CreateDirectory(d);
                    string dstM = Path.Combine(d, "machine.blk");
                    if (!File.Exists(dstM)) File.Copy(defMachine, dstM, true);
                }
            }

            // 3. Ensure USEROPT_HUD_SHOW_TANK_GUNS_AMMO:b=yes is enabled in existing machine.blk files
            string savesRoot = Path.Combine(_clientRuntimeDir, "user", "Saves");
            if (Directory.Exists(savesRoot))
            {
                string[] machines = Directory.GetFiles(savesRoot, "machine.blk", SearchOption.AllDirectories);
                for (int i = 0; i < machines.Length; i++)
                {
                    string mp = machines[i];
                    string text = File.ReadAllText(mp, Encoding.UTF8);
                    if (text.IndexOf("OPTIONS_MODE_GAMEPLAY{", StringComparison.Ordinal) >= 0 &&
                        text.IndexOf("USEROPT_HUD_SHOW_TANK_GUNS_AMMO", StringComparison.Ordinal) < 0)
                    {
                        string nl = text.Contains("\r\n") ? "\r\n" : "\n";
                        string updated = text.Replace("OPTIONS_MODE_GAMEPLAY{", "OPTIONS_MODE_GAMEPLAY{" + nl + "      USEROPT_HUD_SHOW_TANK_GUNS_AMMO:b=yes");
                        File.WriteAllText(mp, updated, new UTF8Encoding(false));
                    }
                }
            }

            // Clear stale graceful_stop.flag
            string stopFlag = Path.Combine(_clientRuntimeDir, "graceful_stop.flag");
            if (File.Exists(stopFlag)) File.Delete(stopFlag);
        }

        private void LaunchClient()
        {
            SyncUiToPrefs();
            SavePrefs();

            HealthCheckResult chk = EvaluateLocalChecks();
            _lastAcesOk = chk.acesOk;
            _lastBundleOk = chk.bundleOk;
            _lastRuntimeOk = chk.runtimeOk;
            ApplyHealthToUi(chk);

            if (!chk.bundleOk || !chk.runtimeOk || !chk.acesOk)
            {
                SelectNav(2);
                MessageBox.Show("启动前自检未通过，请查看“环境自检与诊断”中的红色异常项。", "无法启动", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }

            try
            {
                PrepareClientSandbox();
            }
            catch (Exception ex)
            {
                AppendLog("[ERROR] 初始化运行沙箱失败: " + ex.Message);
                MessageBox.Show("初始化隔离沙箱失败：" + ex.Message, "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
                return;
            }

            string launcherExe = GetBuildFile(_launcherRoot, "build", "wt_aces_launcher.exe");
            string mergedCa = Path.Combine(_clientRuntimeDir, "ca-bundle.crt");
            string rsaDer = GetBuildFile(_launcherRoot, "lobby", "data", "certs", "test-rsa-public.der");
            string rsaPem = GetBuildFile(_launcherRoot, "lobby", "data", "certs", "test-rsa-public.pem");

            List<string> args = new List<string>();
            args.Add("--aces"); args.Add(_prefs.aces_path);
            args.Add("--role"); args.Add("lobby");
            args.Add("--windowed");
            args.Add("--resolution"); args.Add(_prefs.resolution);
            args.Add("--quality"); args.Add(_prefs.quality);
            args.Add("--lobby-server-ip"); args.Add(_prefs.server_ip);
            args.Add("--pubcfg-port"); args.Add(_prefs.pubcfg_port.ToString());
            args.Add("--ca-bundle"); args.Add(mergedCa);
            args.Add("--rsa-der"); args.Add(rsaDer);
            args.Add("--rsa-pem"); args.Add(rsaPem);
            args.Add("--runtime"); args.Add(_clientRuntimeDir);
            args.Add("--timeout-sec"); args.Add("0");
            if (_prefs.sound) args.Add("--sound");
            if (_prefs.auto_login) args.Add("--auto-login");

            StringBuilder argSb = new StringBuilder();
            for (int i = 0; i < args.Count; i++)
            {
                if (i > 0) argSb.Append(' ');
                string a = args[i];
                if (a.IndexOf(' ') >= 0 || a.IndexOf('\t') >= 0 || a.Length == 0)
                    argSb.Append('"').Append(a).Append('"');
                else
                    argSb.Append(a);
            }

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = launcherExe;
            psi.Arguments = argSb.ToString();
            psi.WorkingDirectory = _launcherRoot;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;

            try
            {
                _activeChildPid = 0;
                Process p = new Process();
                p.StartInfo = psi;
                p.EnableRaisingEvents = true;
                p.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (!string.IsNullOrEmpty(e.Data))
                    {
                        Match m = Regex.Match(e.Data, @"Child PID=(\d+)");
                        if (m.Success)
                        {
                            int cpid;
                            if (int.TryParse(m.Groups[1].Value, out cpid)) _activeChildPid = cpid;
                        }
                        AppendLog(e.Data);
                    }
                };
                p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
                {
                    if (!string.IsNullOrEmpty(e.Data)) AppendLog("[STDERR] " + e.Data);
                };
                p.Exited += delegate
                {
                    int code = 0;
                    try { code = p.ExitCode; } catch { }
                    AppendLog(string.Format("客户端已退出，退出码: 0x{0:X8}", code));
                    _activeProc = null;
                    _activeChildPid = 0;
                    if (_win != null && !_isShuttingDown)
                    {
                        _win.Dispatcher.BeginInvoke(new Action(delegate
                        {
                            SetLaunchButtonRunning(false);
                            ApplyHealthToUi(null);
                        }));
                    }
                };

                AppendLog("正在启动联机客户端 -> " + _prefs.server_ip + ":" + _prefs.pubcfg_port);
                p.Start();
                p.BeginOutputReadLine();
                p.BeginErrorReadLine();
                _activeProc = p;
                SetLaunchButtonRunning(true);
                ApplyHealthToUi(null);
            }
            catch (Exception ex)
            {
                AppendLog("[ERROR] 启动失败: " + ex.Message);
                MessageBox.Show("无法拉起 wt_aces_launcher.exe：" + ex.Message, "启动失败", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void SetLaunchButtonRunning(bool running)
        {
            if (running)
            {
                _dockLaunchBtn.Content = "优雅关闭游戏";
                _dockLaunchBtn.Background = BrushHex("#EF4444");
                _dockLaunchBtn.Foreground = Brushes.White;
            }
            else
            {
                _dockLaunchBtn.Content = "启动联机客户端";
                LinearGradientBrush lg = new LinearGradientBrush();
                lg.StartPoint = new Point(0, 0);
                lg.EndPoint = new Point(1, 1);
                lg.GradientStops.Add(new GradientStop(HexColor("#38BDF8"), 0));
                lg.GradientStops.Add(new GradientStop(HexColor("#0EA5E9"), 1));
                lg.Freeze();
                _dockLaunchBtn.Background = lg;
                _dockLaunchBtn.Foreground = BrushHex("#06131F");
            }
        }

        private void StopActiveClientGracefully()
        {
            try
            {
                Directory.CreateDirectory(_clientRuntimeDir);
                string stopFlag = Path.Combine(_clientRuntimeDir, "graceful_stop.flag");
                File.WriteAllText(stopFlag, "stop", Encoding.UTF8);
                AppendLog("已写入 graceful_stop.flag，正在请求游戏优雅退出…");
            }
            catch (Exception ex)
            {
                AppendLog("[WARN] 发送优雅退出信号失败: " + ex.Message);
            }
        }
    }
}
