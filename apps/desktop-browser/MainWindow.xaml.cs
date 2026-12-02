using System.IO;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace Aadhi.Browser;

public partial class MainWindow : Window
{
    private const string WorkspaceUrl = "https://aadhi.online/";
    private static readonly string DataFolder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AADHI", "Browser");
    private Task<CoreWebView2Environment>? environment;

    private WebView2? ActiveView => (Tabs.SelectedItem as TabItem)?.Content as WebView2;

    public MainWindow()
    {
        InitializeComponent();
        Loaded += async (_, _) => await CreateTab();
        Closed += (_, _) =>
        {
            foreach (TabItem tab in Tabs.Items)
                (tab.Content as WebView2)?.Dispose();
        };
    }

    private static bool Website(string value, out Uri? uri) =>
        Uri.TryCreate(value, UriKind.Absolute, out uri) &&
        uri.Scheme is "https" or "http" && uri.Host.Length > 0 && uri.UserInfo.Length == 0;

    private async Task CreateTab(string? target = null)
    {
        var view = new WebView2();
        var tab = new TabItem { Header = "New tab", Content = view };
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
                if (Website(args.Uri, out _)) return;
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
            };
            if (target is not null && Website(target, out _)) core.Navigate(target);
            else if (ActiveView == view)
            {
                Status.Text = "Enter a website address to start browsing.";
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

    private void Navigate(object sender, RoutedEventArgs args)
    {
        if (ActiveView?.CoreWebView2 is not { } core) return;
        var value = Address.Text.Trim();
        if (Website(value, out var uri) ||
            (!value.Contains("://", StringComparison.Ordinal) && Website("https://" + value, out uri)))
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

    private async void CloseTab(object sender, RoutedEventArgs args)
    {
        if (Tabs.SelectedItem is not TabItem tab) return;
        Tabs.Items.Remove(tab);
        (tab.Content as WebView2)?.Dispose();
        if (Tabs.Items.Count == 0) await CreateTab();
    }

    private void TabChanged(object sender, SelectionChangedEventArgs args)
    {
        if (args.Source != Tabs) return;
        Address.Text = ActiveView?.CoreWebView2?.Source is { } source && Website(source, out _) ? source : "";
        Status.Text = "";
    }
}
