using System.Text.Json;
using System.Text.Json.Nodes;
using Amanu.App;
using Amanu.Core.Configuration;
using Amanu.Core.Processing;
using Xunit;

namespace Amanu.Live.Tests;

public sealed class LanguageServicesTests
{
    private static AppSettings Settings(string provider) => new()
    {
        Unknown = new()
        {
            ["ai"] = JsonSerializer.SerializeToElement(new { choice = new { provider, model = "fixture", effort = "", speed = "" } }),
            ["glossary"] = JsonSerializer.SerializeToElement(new[] { new { name = "Zelmap" } }),
        },
    };

    [Theory]
    [InlineData(EgressPurpose.Summary, "summary")]
    [InlineData(EgressPurpose.SpeakerNames, "speaker_names")]
    public async Task Recorder_pins_the_shared_choice(EgressPurpose purpose, string task)
    {
        var settings = Settings("fixture-api");
        var handler = new Handler();
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567\n" };
        var answer = await models.AskAsync(purpose, "rules", "speech", CancellationToken.None);
        Assert.Equal(new LanguageModelAnswer("reply", "fixture-api", "actual"), answer);
        var request = Assert.Single(handler.Posts);
        Assert.Equal("http://127.0.0.1:4567/api/ai/recorder", request.Url);
        Assert.True(JsonElement.DeepEquals(JsonSerializer.SerializeToElement(new { task, system = "rules", prompt = "speech", provider = "fixture-api", model = "fixture" }), request.Body));
        settings.SpeakerNames.Enabled = false;
        Assert.Empty(models.For(EgressPurpose.SpeakerNames));
        settings.Summary.Enabled = false;
        Assert.Empty(models.For(EgressPurpose.Summary));
        settings.Summary.Enabled = true;
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice = new { provider = "fixture-api", model = "fixture" } });
        Assert.Empty(models.For(EgressPurpose.Summary));
    }

    [Fact]
    public void Local_stays_local_until_setup_saves()
    {
        var settings = Settings("fixture-api");
        settings.Summary.Backend = "ollama";
        settings.Summary.OllamaModel = "local";
        using var http = new HttpClient(new Handler());
        var models = new LanguageModels(http, new SecretStore(), () => settings);
        foreach (var purpose in Enum.GetValues<EgressPurpose>())
        {
            var route = MeetingEgress.Effective(settings);
            Assert.Equal(new EgressRoute("ollama", "local"), route);
            var backend = Assert.Single(models.For(purpose));
            Assert.Equal(route.Preference, backend.Name);
            Assert.NotNull(backend.AskDirect);
        }
        var choice = settings.Unknown!["ai"].GetProperty("choice");
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice, windows_choice_confirmed = true });
        Assert.Equal("fixture-api", MeetingEgress.Effective(settings).Preference);
        Assert.Null(Assert.Single(models.For(EgressPurpose.SpeakerNames)).AskDirect);
    }

    [Fact]
    public void Remote_ollama_requires_setup_confirmation()
    {
        var settings = Settings("ollama");
        settings.Summary.Backend = "ollama";
        settings.Summary.OllamaModel = "local";
        settings.Summary.OllamaBaseUrl = "http://localhost:9000";
        const string remote = "https://remote.invalid";
        Assert.True(MeetingEgress.Effective(settings, "127.0.0.1:8000").Shared);
        MeetingEgress.SetSummariesEnabled(settings, false);
        MeetingEgress.SetSummariesEnabled(settings, true);
        Assert.Equal(new EgressRoute("ollama", "local"), MeetingEgress.Effective(settings, remote));
        var choice = settings.Unknown!["ai"].GetProperty("choice");
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice, windows_choice_confirmed = true });
        Assert.Equal(remote, MeetingEgress.Effective(settings, remote).OllamaBaseUrl);
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void Enabling_summaries_adopts_only_a_complete_choice(bool complete)
    {
        var settings = Settings("fixture-api");
        settings.Summary.Enabled = false;
        settings.Summary.Backend = "none";
        if (!complete) settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new
            { choice = new { provider = "fixture-api", model = "fixture" } });
        Assert.Null(MeetingEgress.Route(EgressPurpose.Summary, settings));
        MeetingEgress.SetSummariesEnabled(settings, true);
        Assert.True(settings.Summary.Enabled);
        var route = MeetingEgress.Route(EgressPurpose.Summary, settings);
        if (complete) Assert.Equal("fixture-api", route?.Preference);
        else Assert.Null(route);
        Assert.False(settings.Unknown!["ai"].TryGetProperty("windows_choice_confirmed", out _));
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void Summary_opt_in_survives_restart_until_choice_or_withdrawal(bool withdraw)
    {
        var directory = Directory.CreateTempSubdirectory();
        try
        {
            var store = new AppSettingsStore(Path.Combine(directory.FullName, "config.json"), directory.FullName);
            File.WriteAllText(store.ConfigPath, """{"summary":{"enabled":false,"backend":"none","extra":1},"ai":{"extra":2}}""");
            void Toggle(bool enabled)
            {
                var previous = store.Load().Settings;
                var next = previous.Clone();
                MeetingEgress.SetSummariesEnabled(next, enabled);
                store.Save(next, previous);
            }
            Toggle(true);
            var pending = store.Load().Settings;
            Assert.False(pending.Unknown!["ai"].TryGetProperty("choice", out _));
            Assert.Null(MeetingEgress.Route(EgressPurpose.Summary, pending));
            if (withdraw) Toggle(false);

            // An older picker writes only ai.choice.
            var json = JsonNode.Parse(File.ReadAllText(store.ConfigPath))!;
            Assert.Equal(1, json["summary"]!["extra"]!.GetValue<int>());
            Assert.Equal(2, json["ai"]!["extra"]!.GetValue<int>());
            json["ai"]!["choice"] = JsonSerializer.SerializeToNode(Settings("fixture-api").Unknown!["ai"].GetProperty("choice"));
            File.WriteAllText(store.ConfigPath, json.ToJsonString());
            var saved = store.Load().Settings;
            Assert.Equal(!withdraw, MeetingEgress.Effective(saved).Shared);
            Assert.Equal(withdraw ? null : "fixture-api", MeetingEgress.Route(EgressPurpose.Summary, saved)?.Preference);
        }
        finally { directory.Delete(true); }
    }

    [Fact]
    public async Task Partial_migration_keeps_only_an_explicit_route()
    {
        var settings = Settings("ollama");
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice = new { provider = "ollama", model = "local" } });
        settings.Summary.OllamaBaseUrl = "https://legacy.invalid";
        settings.Summary.OllamaModel = "local";
        var handler = new Handler();
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings);
        var failure = await Assert.ThrowsAsync<ProcessingFailure>(() =>
            models.AskAsync(EgressPurpose.SpeakerNames, "rules", "speech", CancellationToken.None));
        Assert.Equal(FailureKind.Environmental, failure.Kind);
        Assert.Empty(handler.Posts);
        settings.Summary.Backend = "ollama";
        await models.AskAsync(EgressPurpose.SpeakerNames, "rules", "speech", CancellationToken.None);
        Assert.Equal("https://legacy.invalid/api/chat", Assert.Single(handler.Posts).Url);
        settings.Summary.Backend = "codex-cli";
        settings.Summary.OpenAiModel = "local";
        Assert.Equal(new EgressRoute("codex-cli", "local"), MeetingEgress.Effective(settings));
    }

    [Theory]
    [InlineData("false", "false")]
    [InlineData("true", "true")]
    [InlineData("deep", "\"deep\"")]
    public async Task Shared_ollama_uses_discovery_host_and_thinking(string effort, string expected)
    {
        var settings = Settings("ollama");
        settings.Summary.OllamaBaseUrl = "https://legacy.invalid";
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice = new { provider = "ollama", model = "fixture", effort, speed = "" } });
        var handler = new Handler();
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings);
        await models.AskAsync(EgressPurpose.SpeakerNames, "rules", "speech", CancellationToken.None);
        var post = Assert.Single(handler.Posts);
        Assert.Equal(MeetingEgress.OllamaHost(Environment.GetEnvironmentVariable("OLLAMA_HOST")) + "/api/chat", post.Url);
        Assert.Equal("http://localhost:9000", MeetingEgress.OllamaHost("localhost:9000/"));
        Assert.Equal(new SummarySettings().OllamaBaseUrl, MeetingEgress.OllamaHost(null));
        Assert.Equal(expected, post.Body.GetProperty("think").GetRawText());
    }

    [Theory]
    [InlineData("AI_UNAVAILABLE: task", FailureKind.Environmental)]
    [InlineData("AI_CHOICE: partial", FailureKind.Environmental)]
    [InlineData("AI_LOGIN: key", FailureKind.Environmental)]
    [InlineData("unsupported", FailureKind.Environmental)]
    [InlineData("changed", FailureKind.Environmental)]
    [InlineData("timeout", FailureKind.Transient)]
    [InlineData("AI_BUSY: busy", FailureKind.Transient)]
    public async Task Only_submitted_work_spends_attempts(string error, FailureKind kind)
    {
        Assert.True(AmanuRuntime.AssistantHttp.Timeout > TimeSpan.FromSeconds(1820));
        var settings = Settings("fixture-api");
        using var http = new HttpClient(new Handler(error: error));
        var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567" };
        var failure = await Assert.ThrowsAsync<ProcessingFailure>(() =>
            models.AskAsync(EgressPurpose.Summary, "rules", "speech", CancellationToken.None));
        Assert.Equal(kind, failure.Kind);
    }

    [Theory]
    [InlineData("AI_UNAVAILABLE: key", "fixture", true, null)]
    [InlineData("AI_CHOICE: partial", "fixture", true, null)]
    [InlineData("AI_UNAVAILABLE: task", "different", false, null)]
    [InlineData("AI_UNAVAILABLE: task", "fixture", false, "https://legacy.invalid/v1")]
    [InlineData("changed", "fixture", false, null)]
    [InlineData("timeout", "fixture", false, null)]
    public async Task Legacy_key_requires_an_exact_match(string error, string model, bool succeeds, string? server)
    {
        var settings = Settings("openai");
        settings.Summary.Backend = "openai-api";
        settings.Summary.OpenAiModel = model;
        if (server is not null) settings.Summary.OpenAiBaseUrl = server;
        var handler = new Handler(error: error);
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings)
        {
            Assistant = http, AssistantPort = () => "4567",
            LegacyKey = _ => "legacy",
        };
        var call = models.AskAsync(EgressPurpose.SpeakerNames, "rules", "speech", CancellationToken.None);
        if (succeeds)
        {
            Assert.Equal("openai-api", (await call).Backend);
            Assert.Equal(2, handler.Posts.Count);
        }
        else
        {
            await Assert.ThrowsAsync<ProcessingFailure>(() => call);
            Assert.Single(handler.Posts);
        }
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task Only_empty_glossary_skips_preparation(bool cleared)
    {
        var settings = Settings("ollama");
        if (cleared) settings.Unknown!["glossary"] = JsonSerializer.SerializeToElement(Array.Empty<string>());
        else settings.Unknown!.Remove("glossary");
        var handler = new Handler();
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567" };
        await models.AskAsync(EgressPurpose.Summary, "rules", "speech", CancellationToken.None);
        Assert.Equal(cleared ? 1 : 2, handler.Posts.Count);
    }

    [Theory]
    [InlineData("custom")]
    [InlineData("ollama")]
    public async Task Correct_before_splitting_and_mark_only_the_merge(string provider)
    {
        var directory = Directory.CreateTempSubdirectory();
        try
        {
            const string address = "http://localhost:9000/v1";
            const string header = "hint\nTranscript:\n";
            var settings = Settings(provider);
            var choice = settings.Unknown!["ai"].GetProperty("choice");
            settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice, custom_base_url = address });
            var transcript = string.Concat(Enumerable.Repeat("**[0:12] them:** xel\r\n", 2600));
            var corrected = transcript.Replace("xel", "Zelmap", StringComparison.Ordinal);
            var handler = new Handler(prepared: header + corrected);
            using var http = new HttpClient(handler);
            var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567" };
            await new SummaryService(models, () => settings).GenerateAsync(directory.FullName, transcript, CancellationToken.None);
            Assert.Equal(4, handler.Posts.Count);
            var first = handler.Posts[0];
            Assert.EndsWith("/prepare", first.Url);
            Assert.Equal("before_split", first.Body.GetProperty("phase").GetString());
            Assert.Equal("Transcript:\n" + transcript, first.Body.GetProperty("prompt").GetString());
            var calls = handler.Posts.Skip(1).Select(request => request.Body).ToArray();
            if (provider == "custom")
            {
                Assert.All(calls, request =>
                {
                    Assert.Equal(address, request.GetProperty("custom_base_url").GetString());
                    Assert.Equal("true", request.GetProperty("prepared").GetString());
                });
                Assert.All(calls.Take(2), request => Assert.False(request.TryGetProperty("phase", out _)));
                Assert.Equal("merge", calls.Last().GetProperty("phase").GetString());
            }
            var prompts = calls.Select(request => provider == "custom" ? request.GetProperty("prompt").GetString()!
                : request.GetProperty("messages")[1].GetProperty("content").GetString()!).ToArray();
            Assert.All(prompts.Take(2), prompt =>
            {
                Assert.StartsWith(header, prompt);
                Assert.True(prompt.Length <= SummaryChunker.MaximumCharacters);
            });
            Assert.Equal(corrected, string.Concat(prompts.Take(2).Select(prompt => prompt[header.Length..])));
            Assert.StartsWith("hint\nreply", prompts.Last());
        }
        finally { directory.Delete(true); }
    }

    [Theory]
    [InlineData("summary.enabled", false, 1, null)]
    [InlineData("ai.choice.provider", "ollama", 2, null)]
    [InlineData("ai.choice.model", "other", 1, null)]
    [InlineData("ai.custom_base_url", "http://localhost:9000", 1, null)]
    [InlineData("summary.ollama_base_url", "http://localhost:9000", 2, null)]
    [InlineData("summary.enabled", false, 1, "AI_UNAVAILABLE: key")]
    public async Task Route_change_stops_before_next_chunk_merge_or_retry(string change, object value, int after, string? error)
    {
        var directory = Directory.CreateTempSubdirectory();
        try
        {
            var settings = Settings("custom");
            settings.Unknown!["glossary"] = JsonSerializer.SerializeToElement(Array.Empty<string>());
            var choice = settings.Unknown!["ai"].GetProperty("choice");
            settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice, custom_base_url = "https://first.invalid/v1" });
            if (change == "summary.ollama_base_url")
            {
                settings.Unknown!.Remove("ai");
                settings.Summary.Backend = "ollama";
                settings.Summary.OllamaBaseUrl = "https://first.invalid";
            }
            if (error is not null)
            {
                settings.Summary.Backend = "openai-api";
                settings.Summary.OpenAiModel = "fixture";
                settings.Summary.OpenAiBaseUrl = "https://first.invalid/v1";
            }
            var changed = SettingsDocument.With(settings, change, JsonSerializer.SerializeToNode(value), directory.FullName);
            var handler = new Handler(error: error);
            AppSettings Read() => handler.Posts.Count >= after ? changed : settings;
            using var http = new HttpClient(handler);
            var models = new LanguageModels(http, new SecretStore(), Read)
                { Assistant = http, AssistantPort = () => "4567", LegacyKey = _ => "legacy" };
            var transcript = new string('x', SummaryChunker.MaximumCharacters + 1);
            var path = Path.Combine(directory.FullName, "transcript.md");
            await File.WriteAllTextAsync(path, transcript);
            var failure = await Assert.ThrowsAsync<ProcessingFailure>(() =>
                new SummaryService(models, Read).GenerateAsync(directory.FullName, transcript, CancellationToken.None));
            Assert.Equal(FailureKind.Environmental, failure.Kind);
            Assert.Equal(after, handler.Posts.Count);
            Assert.Equal(transcript, await File.ReadAllTextAsync(path));
            Assert.False(File.Exists(Path.Combine(directory.FullName, "summary.md")));
        }
        finally { directory.Delete(true); }
    }

    [Theory]
    [InlineData(null)]
    [InlineData("70000")]
    [InlineData("4567")]
    [InlineData("4568")]
    public async Task Missing_or_stale_service_defers_without_replacing_files(string? port)
    {
        var directory = Directory.CreateTempSubdirectory();
        try
        {
            var settings = Settings("custom");
            var handler = new Handler(online: false);
            using var http = new HttpClient(handler);
            var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => port };
            foreach (var file in new[] { "source.wav", "transcript.md", "summary.md" })
                await File.WriteAllTextAsync(Path.Combine(directory.FullName, file), "original");
            var failure = await Assert.ThrowsAsync<ProcessingFailure>(() =>
                new SummaryService(models, () => settings).GenerateAsync(directory.FullName, "speech", CancellationToken.None));
            Assert.Equal(FailureKind.Environmental, failure.Kind);
            Assert.Equal(ProcessingFailure.FromHttp("MeetOnTrack", null, null).Message, failure.Message);
            Assert.Empty(handler.Posts);
            foreach (var file in new[] { "source.wav", "transcript.md", "summary.md" })
                Assert.Equal("original", await File.ReadAllTextAsync(Path.Combine(directory.FullName, file)));
        }
        finally { directory.Delete(true); }
    }

    [Fact]
    public async Task Offline_direct_summary_uses_bundled_spelling_before_splitting()
    {
        var settings = Settings("ollama");
        settings.Unknown!["glossary"] = JsonSerializer.SerializeToElement(new[] { new { name = "Zelmap", mishearings = new[] { "zel map" } } });
        var handler = new Handler(online: false);
        using var http = new HttpClient(handler);
        const string speech = "Transcript:\n**[0:12] them:** zel map\r\n";
        const string corrected = "Zelmap\nTranscript:\n**[0:12] them:** Zelmap\r\n";
        var models = new LanguageModels(http, new SecretStore(), () => settings)
        {
            Assistant = http, AssistantPort = () => "4567",
            OfflinePrepare = (prompt, merge, _) =>
            {
                Assert.False(merge);
                Assert.Equal(speech, prompt);
                return Task.FromResult(corrected);
            },
        };
        await models.AskAsync(EgressPurpose.Summary, "rules", speech, CancellationToken.None);
        Assert.Equal(corrected, Assert.Single(handler.Posts).Body.GetProperty("messages")[1].GetProperty("content").GetString());
    }

    [Theory]
    [InlineData(true, EgressPurpose.Summary, "prepared")]
    [InlineData(false, EgressPurpose.Summary, "original")]
    [InlineData(true, EgressPurpose.SpeakerNames, "original")]
    public async Task Direct_provider_uses_local_spelling_only_for_summaries(bool online, EgressPurpose purpose, string expected)
    {
        var settings = Settings("ollama");
        var handler = new Handler(online);
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567" };
        await models.AskAsync(purpose, "rules", "original", CancellationToken.None);
        Assert.Equal(expected == "prepared" ? 2 : 1, handler.Posts.Count);
        var body = handler.Posts.Last().Body;
        Assert.Equal("fixture", body.GetProperty("model").GetString());
        Assert.Equal(expected, body.GetProperty("messages")[1].GetProperty("content").GetString());
    }

    private sealed class Handler(bool online = true, string? error = null, string prepared = "prepared") : HttpMessageHandler
    {
        public List<(string Url, JsonElement Body)> Posts { get; } = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            var uri = request.RequestUri!;
            if (uri.AbsolutePath == "/v1/chat/completions") Assert.Equal("legacy", request.Headers.Authorization?.Parameter);
            else Assert.Null(request.Headers.Authorization);
            if (uri.Port == 4568) throw new HttpRequestException("offline");
            if (uri.AbsolutePath == "/api/health")
                return new() { Content = new StringContent(online ? """{"service":"meeting-copilot"}""" : """{"service":"other"}""") };
            Assert.Equal(HttpMethod.Post, request.Method);
            var content = request.Content!;
            if (uri.Port == 4567) Assert.True(content.Headers.ContentLength > 0);
            var body = await content.ReadAsStringAsync(cancellationToken);
            Posts.Add((uri.AbsoluteUri, JsonSerializer.Deserialize<JsonElement>(body)));
            if (uri.AbsolutePath == "/api/ai/recorder" && error is not null)
            {
                if (error == "timeout") throw new TaskCanceledException();
                return new(error switch
                    {
                        "changed" => System.Net.HttpStatusCode.Conflict,
                        "unsupported" => System.Net.HttpStatusCode.BadRequest,
                        _ => System.Net.HttpStatusCode.InternalServerError,
                    })
                    { Content = new StringContent(JsonSerializer.Serialize(new { ok = false, error })) };
            }
            return new() { Content = new StringContent(uri.AbsolutePath switch
            {
                "/api/ai/recorder" => """{"ok":true,"text":"reply","model":"actual"}""",
                "/api/ai/recorder/prepare" => JsonSerializer.Serialize(new { ok = true, text = prepared }),
                "/v1/chat/completions" => """{"choices":[{"message":{"content":"reply"}}]}""",
                "/api/chat" => """{"message":{"content":"reply"}}""",
                _ => throw new InvalidOperationException(),
            }) };
        }
    }
}
