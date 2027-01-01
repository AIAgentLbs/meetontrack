using System.IO;
using System.Net.Http;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text.Json;
using Amanu.Core.Configuration;
using Amanu.Core.Processing;
using static Amanu.Core.Localization.Localized;

namespace Amanu.App;

internal sealed class CloudSpeech
{
    internal const string Id = TranscriptionSettings.MeetOnTrackCloud;
    internal static string Label => EngineResolver.DisplayName(Id);
    internal static string Inactive => T("An active plan is required.", "Нужна активная подписка.");
    internal static string Exhausted => T("All transcription hours are used.", "Часы расшифровки закончились.");
    internal static readonly HttpClient Client = new(new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
        { Timeout = TimeSpan.FromMinutes(30) };

    internal string Origin { get; }
    internal string Authorization { get; }
    private readonly JsonElement identity;

    private CloudSpeech(string origin, string token, JsonElement account)
    {
        Origin = origin;
        Authorization = "Bearer " + token;
        identity = account;
    }

    internal static bool Connected(AppSettings settings)
    {
        if (settings.Unknown is null || !settings.Unknown.TryGetValue("cloud_account", out var account) || account.ValueKind != JsonValueKind.Object)
            return false;
        foreach (var key in new[] { "url", "email", "workspace" })
            if (!account.TryGetProperty(key, out var value) || value.ValueKind != JsonValueKind.String || string.IsNullOrEmpty(value.GetString()))
                return false;
        return true;
    }

    internal static CloudSpeech? Load(AppSettings settings)
    {
        if (!Connected(settings)) return null;
        var directory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".config", "meeting-copilot");
#if DEBUG
        if (Environment.GetEnvironmentVariable("AMANU_TEST_DATA") is { Length: > 0 } test)
            directory = Path.Combine(test, "config");
#endif
        try
        {
            var bytes = ProtectedData.Unprotect(File.ReadAllBytes(Path.Combine(directory, "cloud.dpapi")), null, DataProtectionScope.CurrentUser);
            try { return Parse(settings.Unknown!["cloud_account"], bytes); }
            finally { CryptographicOperations.ZeroMemory(bytes); }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or CryptographicException
                                   or JsonException or InvalidOperationException or KeyNotFoundException)
        {
            return null;
        }
    }

    // cloud_sync.py binds the token to all three fields, including the exact destination.
    internal static CloudSpeech? Parse(JsonElement account, byte[] bytes)
    {
        using var document = JsonDocument.Parse(bytes);
        var pair = document.RootElement;
        if (pair.ValueKind != JsonValueKind.Array || pair.GetArrayLength() != 2 || !JsonElement.DeepEquals(pair[0], account)
            || pair[1].GetString() is not { Length: 43 } token || token.Any(c => !char.IsAsciiLetterOrDigit(c) && c != '_' && c != '-')
            || account.GetProperty("workspace").GetString() is not { Length: > 0 }
            || account.GetProperty("email").GetString() is not { Length: > 0 }
            || !Uri.TryCreate(account.GetProperty("url").GetString(), UriKind.Absolute, out var url)
            || url.UserInfo != "" || url.AbsolutePath != "/" || url.Query != "" || url.Fragment != ""
            || !(url.Scheme == "https" || (url.Scheme == "http" && url.Host is "localhost" or "127.0.0.1")))
            return null;
        return new(url.GetLeftPart(UriPartial.Authority), token, account);
    }

    internal static async Task<string?> ReasonAsync(AppSettings settings)
    {
        var cloud = Load(settings);
        return cloud is null ? EngineResolver.CloudUnavailable : await cloud.ReasonAsync(CancellationToken.None);
    }

    internal async Task<string?> ReasonAsync(CancellationToken cancellationToken)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(TimeSpan.FromSeconds(10));
        using var request = new HttpRequestMessage(HttpMethod.Get, Origin + "/api/account");
        request.Headers.Add("Authorization", Authorization);
        try
        {
            using var response = await Client.SendAsync(request, timeout.Token).ConfigureAwait(false);
            if (response.IsSuccessStatusCode)
                return Reason(await response.Content.ReadFromJsonAsync<JsonElement>(timeout.Token).ConfigureAwait(false));
        }
        catch (Exception e) when (e is HttpRequestException or OperationCanceledException or JsonException
                                   or InvalidOperationException or KeyNotFoundException or FormatException or IOException)
        {
            cancellationToken.ThrowIfCancellationRequested();
        }
        return EngineResolver.CloudUnavailable;
    }

    internal string? Reason(JsonElement account)
    {
        if (!JsonElement.DeepEquals(identity.GetProperty("email"), account.GetProperty("email"))
            || !JsonElement.DeepEquals(identity.GetProperty("workspace"), account.GetProperty("workspace")))
            return EngineResolver.CloudUnavailable;
        if (!account.GetProperty("features").GetProperty("transcription").GetBoolean()) return Inactive;
        var limit = account.GetProperty("limits").GetProperty("transcription_seconds");
        return limit.ValueKind != JsonValueKind.Null && account.GetProperty("usage").GetProperty("transcription_seconds").GetInt64() >= limit.GetInt64()
            ? Exhausted : null;
    }
}
