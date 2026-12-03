using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace Aadhi.Browser;

public partial class MainWindow : Window
{
    private const string WorkspaceUrl = "https://aadhi.online/";
    private static readonly string DataFolder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AADHI", "Browser");
    private static readonly string HistoryPath = Path.Combine(DataFolder, "browsing-history.txt");
    private static readonly string BookmarksPath = Path.Combine(DataFolder, "bookmarks.txt");
    private static readonly string AppearancePath = Path.Combine(DataFolder, "appearance.txt");
    private Task<CoreWebView2Environment>? environment;
    private readonly List<Uri> history = [];
    private readonly List<Uri> bookmarks = [];
    private bool clearingData;

    private WebView2? ActiveView => (Tabs.SelectedItem as TabItem)?.Tag as WebView2;

    public MainWindow()
    {
        InitializeComponent();
        Appearance.SelectedIndex = ReadAppearance() == "dark" ? 1 : 0;
        LoadPages(HistoryPath, history, 100);
        LoadPages(BookmarksPath, bookmarks);
        Loaded += async (_, _) => await CreateTab();
        Closed += (_, _) =>
        {
            foreach (TabItem tab in Tabs.Items)
                (tab.Tag as WebView2)?.Dispose();
        };
    }

    private static string ReadAppearance()
    {
        try { return File.ReadAllText(AppearancePath); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return "light"; }
    }

    private void ChangeAppearance(object sender, SelectionChangedEventArgs args)
    {
        if (Appearance?.SelectedItem is not ComboBoxItem { Tag: string theme }) return;
        bool dark = theme == "dark";
        Resources["BrowserCanvas"] = Brush(dark ? "#0D1324" : "#F2F5FC");
        Resources["BrowserSurface"] = Brush(dark ? "#171F34" : "#FFFFFF");
        Resources["BrowserText"] = Brush(dark ? "#F0F3FF" : "#151E3A");
        Resources["BrowserBorder"] = Brush(dark ? "#3C4B6C" : "#C8D2E9");

        try
        {
            Directory.CreateDirectory(DataFolder);
            File.WriteAllText(AppearancePath, theme);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            if (Status is not null) Status.Text = "Could not save the appearance preference.";
        }
    }

    private static SolidColorBrush Brush(string color) => new((Color)ColorConverter.ConvertFromString(color));

    private static bool Website(string value, out Uri? uri) =>
        Uri.TryCreate(value, UriKind.Absolute, out uri) &&
        uri.Scheme is "https" or "http" && uri.Host.Length > 0 && uri.UserInfo.Length == 0;

    private static void LoadPages(string file, List<Uri> pages, int limit = int.MaxValue)
    {
        try
        {
            foreach (var line in File.ReadLines(file).Take(limit))
            {
                if (Website(line, out var url) && !pages.Contains(url!)) pages.Add(url!);
            }
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    private static void SavePages(string file, IEnumerable<Uri> entries)
    {
        Directory.CreateDirectory(DataFolder);
        var temporaryPath = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            File.WriteAllLines(temporaryPath, entries.Select(url => url.AbsoluteUri));
            File.Move(temporaryPath, file, overwrite: true);
        }
        finally
        {
            File.Delete(temporaryPath);
        }
    }

    private async Task CreateTab(string? target = null)
    {
        var view = new WebView2 { Visibility = Visibility.Hidden };
        var start = new ContentControl { ContentTemplate = (DataTemplate)Resources["NewTabPage"], Content = true };
        var content = new Grid();
        content.Children.Add(start);
        content.Children.Add(view);
        var tab = new TabItem { Header = "New tab", Content = content, Tag = view };
        Tabs.Items.Add(tab);
        Tabs.SelectedItem = tab;
        Status.Text = "Starting browser…";
        try
        {
            environment ??= CoreWebView2Environment.CreateAsync(userDataFolder: DataFolder);
            await view.EnsureCoreWebView2Async(await environment);
            if (!Tabs.Items.Contains(tab)) return;
            var core = view.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.PermissionRequested += (_, args) => args.State = CoreWebView2PermissionState.Deny;
            core.NewWindowRequested += async (sender, args) =>
            {
                args.Handled = true;
                if (args.IsUserInitiated && Website(args.Uri, out _))
                    await CreateTab(args.Uri);
            };
            core.NavigationStarting += (sender, args) =>
            {
                if (Website(args.Uri, out _))
                {
                    start.Visibility = Visibility.Collapsed;
                    view.Visibility = Visibility.Visible;
                    return;
                }
                args.Cancel = true;
                if (ActiveView == view) Status.Text = "Only HTTP and HTTPS pages can be opened.";
            };
            core.SourceChanged += (_, _) =>
            {
                if (ActiveView == view) Address.Text = core.Source;
            };
            core.DocumentTitleChanged += (_, _) =>
            {
                var title = core.DocumentTitle;
                tab.Header = title.Length > 30 ? title[..30] + "…" : title.Length == 0 ? "New tab" : title;
            };
            core.NavigationCompleted += (_, args) =>
            {
                if (ActiveView == view)
                    Status.Text = args.IsSuccess ? "" : $"Navigation failed: {args.WebErrorStatus}";

                if (args.IsSuccess && !clearingData && Website(core.Source, out var visited))
                {
                    history.Remove(visited!);
                    history.Insert(0, visited!);
                    if (history.Count > 100) history.RemoveAt(history.Count - 1);
                    try
                    {
                        SavePages(HistoryPath, history);
                    }
                    catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                    {
                        if (ActiveView == view) Status.Text = "Could not save browsing history.";
                    }
                }
            };
            if (target is not null && Website(target, out _)) core.Navigate(target);
            else if (ActiveView == view)
            {
                Status.Text = "Search or enter a website address.";
                Address.Focus();
            }
        }
        catch (Exception)
        {
            if (environment?.IsFaulted == true) environment = null;
            if (ActiveView == view)
                Status.Text = "Browser startup failed. Check that the Microsoft Edge WebView2 Runtime is installed.";
        }
    }

    private void Navigate(object sender, RoutedEventArgs args) => NavigateInput(Address.Text);

    private void NavigateFromStart(object sender, RoutedEventArgs args)
    {
        if (sender is Button { Parent: DockPanel form } && form.Children.OfType<TextBox>().FirstOrDefault() is { } input)
            NavigateInput(input.Text);
    }

    private void StartAddressKeyDown(object sender, KeyEventArgs args)
    {
        if (args.Key != Key.Enter || sender is not TextBox input) return;
        args.Handled = true;
        NavigateInput(input.Text);
    }

    private void NavigateInput(string input)
    {
        if (ActiveView?.CoreWebView2 is not { } core)
        {
            Status.Text = "The browser is still starting.";
            return;
        }
        var value = input.Trim();
        if (value.Length == 0)
        {
            Status.Text = "Enter an address or search terms.";
            return;
        }
        var explicitAddress = value.Contains("://", StringComparison.Ordinal);
        var looksLikeAddress = explicitAddress ||
            System.Text.RegularExpressions.Regex.IsMatch(value, @"^[^\s]+[:./]") ||
            value.Equals("localhost", StringComparison.OrdinalIgnoreCase);
        if (!looksLikeAddress)
            core.Navigate("https://duckduckgo.com/?q=" + Uri.EscapeDataString(value));
        else if (!value.Any(char.IsWhiteSpace) && (Website(value, out var uri) ||
                 (!explicitAddress && Website("https://" + value, out uri))))
            core.Navigate(uri!.AbsoluteUri);
        else Status.Text = "Enter a valid website address.";
    }

    private void Back(object sender, RoutedEventArgs args)
    {
        if (ActiveView is { CanGoBack: true } view) view.GoBack();
    }

    private void Forward(object sender, RoutedEventArgs args)
    {
        if (ActiveView is { CanGoForward: true } view) view.GoForward();
    }

    private void Reload(object sender, RoutedEventArgs args) => ActiveView?.CoreWebView2?.Reload();
    private async void NewTab(object sender, RoutedEventArgs args) => await CreateTab();
    private async void OpenWorkspace(object sender, RoutedEventArgs args) => await CreateTab(WorkspaceUrl);

    private void OpenDownloads(object sender, RoutedEventArgs args)
    {
        if (ActiveView?.CoreWebView2 is { } core)
            core.OpenDefaultDownloadDialog();
        else
            Status.Text = "Start a browser tab before opening downloads.";
    }

    private async void OpenHistory(object sender, RoutedEventArgs args)
    {
        if (history.Count == 0)
        {
            Status.Text = "No pages in browsing history.";
            return;
        }

        await ShowPages("Browsing history", history);
    }

    private async void OpenBookmarks(object sender, RoutedEventArgs args) =>
        await ShowPages("Bookmarks", bookmarks);

    private async Task ShowPages(string title, List<Uri> pages)
    {
        var list = new ListBox { Margin = new Thickness(12), ItemsSource = pages.ToArray() };
        var open = new Button
        {
            Content = "Open in new tab", IsDefault = true, Margin = new Thickness(12),
            HorizontalAlignment = HorizontalAlignment.Right
        };
        var panel = new DockPanel();
        var actions = new StackPanel { Orientation = Orientation.Horizontal };
        actions.Children.Add(open);
        if (pages == bookmarks)
        {
            var add = new Button { Content = "Bookmark current page", Margin = new Thickness(6) };
            var remove = new Button { Content = "Remove selected", Margin = new Thickness(6) };
            add.Click += (_, _) =>
            {
                var source = ActiveView?.CoreWebView2?.Source;
                if (source is not null && Website(source, out var uri) && !bookmarks.Contains(uri!))
                    UpdateBookmarks(bookmarks.Append(uri!), list);
            };
            remove.Click += (_, _) =>
            {
                if (list.SelectedItem is Uri uri)
                    UpdateBookmarks(bookmarks.Where(page => page != uri), list);
            };
            actions.Children.Add(add);
            actions.Children.Add(remove);
        }
        DockPanel.SetDock(actions, Dock.Bottom);
        panel.Children.Add(actions);
        panel.Children.Add(list);
        var dialog = new Window
        {
            Owner = this, FontFamily = this.FontFamily, Title = title, Width = 640, Height = 370,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Content = panel
        };
        open.Click += (_, _) =>
        {
            if (list.SelectedItem is Uri) dialog.DialogResult = true;
        };
        if (dialog.ShowDialog() == true && list.SelectedItem is Uri selected)
            await CreateTab(selected.AbsoluteUri);
    }

    private void UpdateBookmarks(IEnumerable<Uri> entries, ListBox list)
    {
        var updated = entries.ToArray();
        try
        {
            SavePages(BookmarksPath, updated);
            bookmarks.Clear();
            bookmarks.AddRange(updated);
            list.ItemsSource = updated;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            MessageBox.Show("Could not save bookmarks.", "Bookmarks");
        }
    }

    private async void ClearBrowsingData(object sender, RoutedEventArgs args)
    {
        if (clearingData || ActiveView?.CoreWebView2 is not { } core) return;
        if (MessageBox.Show(this, "Clear cookies, cache, and browsing history for this browser profile? Websites may sign you out. Downloaded files stay on disk.",
                            "Clear browsing data", MessageBoxButton.YesNo, MessageBoxImage.Warning,
                            MessageBoxResult.No) != MessageBoxResult.Yes)
            return;

        clearingData = true;
        try
        {
            await core.Profile.ClearBrowsingDataAsync(CoreWebView2BrowsingDataKinds.AllProfile);
            SavePages(HistoryPath, Array.Empty<Uri>());
            history.Clear();
            Status.Text = "Browsing data cleared for the AADHI browser profile.";
        }
        catch (Exception)
        {
            Status.Text = "Could not clear browsing data. Close other browser tabs and try again.";
        }
        finally
        {
            clearingData = false;
        }
    }

    private async void CloseTab(object sender, RoutedEventArgs args)
    {
        if (Tabs.SelectedItem is not TabItem tab) return;
        Tabs.Items.Remove(tab);
        (tab.Tag as WebView2)?.Dispose();
        if (Tabs.Items.Count == 0) await CreateTab();
    }

    private void TabChanged(object sender, SelectionChangedEventArgs args)
    {
        if (args.Source != Tabs) return;
        Address.Text = ActiveView?.CoreWebView2?.Source is { } source && Website(source, out _) ? source : "";
        Status.Text = "";
    }
}
