using System.Text.Json;
using Amanu.Core.Configuration;

namespace Amanu.Core.Processing;

public enum EgressPurpose
{
    Summary,
    SpeakerNames,
}

public sealed record EgressRoute(string Preference, string? Model, string Effort = "", string Speed = "",
    bool Shared = false, string? OllamaBaseUrl = null);

/// <summary>Setup, summaries and speaker names all use the same effective choice (MEETONTRACK-259).</summary>
public static class MeetingEgress
{
    public static EgressRoute? Route(EgressPurpose purpose, AppSettings settings)
    {
        if (!settings.Summary.Enabled || (purpose == EgressPurpose.SpeakerNames && !settings.SpeakerNames.Enabled))
            return null;
        var route = Effective(settings);
        return route.Preference == "none" ? null : route;
    }

    public static void SetSummariesEnabled(AppSettings settings, bool enabled)
    {
        var summary = settings.Summary;
        // Retire the installer’s disabled selector only when the user turns on a complete choice.
        if (enabled && !summary.Enabled && summary.Backend == "none" && Effective(settings, enabling: true).Shared)
            summary.Backend = new SummarySettings().Backend;
        summary.Enabled = enabled;
    }

    public static EgressRoute Effective(AppSettings settings, string? ollamaHost = null, bool enabling = false)
    {
        var summary = settings.Summary;
        var legacy = Legacy(summary);
        if (settings.Unknown?.GetValueOrDefault("ai") is not { ValueKind: JsonValueKind.Object } ai ||
            !ai.TryGetProperty("choice", out var choice)) return legacy;
        string? Field(string key) => choice.ValueKind == JsonValueKind.Object &&
            choice.TryGetProperty(key, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()?.Trim() : null;
        // Migration can write just provider and model. Only an explicit old route remains usable.
        if (Field("provider") is not { Length: > 0 } provider || Field("model") is not { Length: > 0 } model ||
            Field("effort") is not { } effort || Field("speed") is not { } speed)
            return legacy.Preference == "auto" ? new("", null) : legacy;
        var host = provider == "ollama" ? OllamaHost(ollamaHost ?? Environment.GetEnvironmentVariable("OLLAMA_HOST")) : null;
        if (!ai.TryGetProperty("windows_choice_confirmed", out var saved) || saved.ValueKind != JsonValueKind.True)
        {
            if (legacy.Preference == "none" && !enabling) return legacy;
            if (legacy.Preference == "ollama" && (host is null || IsLocal(summary.OllamaBaseUrl) && !IsLocal(host)))
                return legacy;
        }
        return new(provider, model, effort, speed, Shared: true, OllamaBaseUrl: host);

        static bool IsLocal(string url) => Uri.TryCreate(url, UriKind.Absolute, out var uri) && KeyRouting.IsLocal(uri);
    }

    public static string OllamaHost(string? host)
    {
        host = (string.IsNullOrEmpty(host) ? new SummarySettings().OllamaBaseUrl : host).TrimEnd('/');
        return host.Contains("://", StringComparison.Ordinal) ? host : "http://" + host;
    }

    public static EgressRoute Legacy(SummarySettings summary, string? backend = null) =>
        new(backend ?? summary.Backend, (backend ?? summary.Backend) switch
        {
            "ollama" => summary.OllamaModel,
            "anthropic-api" => summary.AnthropicModel,
            "claude-cli" => summary.Model,
            "openai-api" => summary.OpenAiModel,
            "codex-cli" when summary.OpenAiModel != new SummarySettings().OpenAiModel => summary.OpenAiModel,
            _ => null,
        });
}

/// <summary>
/// Which language-model backends a preference allows, in the order <c>auto</c>
/// walks them: a subscription already paid for (the claude and codex CLIs) beats
/// a metered key, and Ollama is the floor that needs neither network nor account.
/// </summary>
public static class LanguageModelChain
{
    public static readonly IReadOnlyList<string> Order = ["claude-cli", "anthropic-api", "codex-cli", "openai-api", "ollama"];

    /// <summary>
    /// An explicit name returns just that backend, so a deliberate choice is never
    /// second-guessed; a name nobody recognises allows nothing, rather than
    /// meaning <c>auto</c> and sending a meeting to every cloud model before the
    /// one local backend the person misspelt.
    /// </summary>
    public static IReadOnlyList<string> Allowed(string preference, Func<string, bool> present) =>
        preference == "auto"
            ? Order.Where(present).ToArray()
            : Order.Contains(preference) && present(preference) ? [preference] : [];
}

/// <summary>Which key goes to which server. A key is only ever sent to the service it belongs to.</summary>
public static class KeyRouting
{
    /// <summary>
    /// The key for the summary's OpenAI-compatible Base URL. OpenAI's own key goes
    /// to api.openai.com and, as a last resort, to a server on this computer; a
    /// compatible server elsewhere (OpenRouter, Groq) has a key of its own, so the
    /// OpenAI key cannot leak to it and its key cannot leak to OpenAI.
    /// </summary>
    public static string? SummaryOpenAiKey(string baseUrl, string? openAiKey, string? compatibleKey)
    {
        if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri)) return null;
        if (IsOpenAi(uri)) return openAiKey;
        if (!string.IsNullOrWhiteSpace(compatibleKey)) return compatibleKey;
        return IsLocal(uri) ? openAiKey : null;
    }

    public static bool IsOpenAi(Uri uri) =>
        uri.Scheme == Uri.UriSchemeHttps && uri.Host.Equals("api.openai.com", StringComparison.OrdinalIgnoreCase);

    public static bool IsLocal(Uri uri) =>
        uri.IsLoopback || uri.Host.Equals("localhost", StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Whether a server may be sent a meeting: https anywhere, plain http only on
    /// this computer, where nothing crosses a network to be read on the way.
    /// </summary>
    /// <summary>
    /// The settings that name a server meeting content is sent to. Wherever one is
    /// typed — the setup form or Advanced — it must pass <see cref="AcceptableServer"/>
    /// before it is written; Advanced once let a plain-http LAN address through.
    /// </summary>
    public static IReadOnlySet<string> ServerSettings { get; } =
        new HashSet<string>(StringComparer.Ordinal) { "summary.openai_base_url", "summary.ollama_base_url" };

    public static bool AcceptableServer(string url) =>
        Uri.TryCreate(url, UriKind.Absolute, out var uri)
        && (uri.Scheme == Uri.UriSchemeHttps || (uri.Scheme == Uri.UriSchemeHttp && IsLocal(uri)));
}
