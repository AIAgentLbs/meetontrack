using System.Text.Json;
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
    public async Task Shared_choice_sends_only_the_task_and_prompts(EgressPurpose purpose, string task)
    {
        var settings = Settings("fixture-api");
        settings.Summary.Backend = "ollama";
        var handler = new Handler();
        using var http = new HttpClient(handler);
        var models = new LanguageModels(http, new SecretStore(), () => settings) { Assistant = http, AssistantPort = () => "4567\n" };
        var answer = await models.AskAsync(purpose, "rules", "speech", CancellationToken.None);
        Assert.Equal(new LanguageModelAnswer("reply", "fixture-api", "actual"), answer);
        var request = Assert.Single(handler.Posts);
        Assert.Equal("http://127.0.0.1:4567/api/ai/recorder", request.Url);
        Assert.True(JsonElement.DeepEquals(JsonSerializer.SerializeToElement(new { task, system = "rules", prompt = "speech" }), request.Body));
        settings.SpeakerNames.Enabled = false;
        Assert.Empty(models.For(EgressPurpose.SpeakerNames));
        settings.Summary.Enabled = false;
        Assert.Empty(models.For(EgressPurpose.Summary));
        settings.Summary.Enabled = true;
        settings.Unknown!["ai"] = JsonSerializer.SerializeToElement(new { choice = new { provider = "fixture-api", model = "fixture" } });
        Assert.Empty(models.For(EgressPurpose.Summary));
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

    private sealed class Handler(bool online = true) : HttpMessageHandler
    {
        public List<(string Url, JsonElement Body)> Posts { get; } = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Assert.Null(request.Headers.Authorization);
            var uri = request.RequestUri!;
            if (uri.Port == 4568) throw new HttpRequestException("offline");
            if (uri.AbsolutePath == "/api/health")
                return new() { Content = new StringContent(online ? """{"service":"meeting-copilot"}""" : """{"service":"other"}""") };
            Assert.Equal(HttpMethod.Post, request.Method);
            var content = request.Content!;
            if (uri.Port == 4567) Assert.True(content.Headers.ContentLength > 0);
            var body = await content.ReadAsStringAsync(cancellationToken);
            Posts.Add((uri.AbsoluteUri, JsonSerializer.Deserialize<JsonElement>(body)));
            return new() { Content = new StringContent(uri.AbsolutePath switch
            {
                "/api/ai/recorder" => """{"ok":true,"text":"reply","model":"actual"}""",
                "/api/ai/recorder/prepare" => """{"ok":true,"text":"prepared"}""",
                "/api/chat" => """{"message":{"content":"reply"}}""",
                _ => throw new InvalidOperationException(),
            }) };
        }
    }
}
