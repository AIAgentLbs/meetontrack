using System.Text.Json;
using Amanu.App;
using Amanu.Core.Configuration;
using Amanu.Core.Processing;
using Xunit;

namespace Amanu.Live.Tests;

public sealed class AssemblyAiRequestTests
{
    [Fact]
    public void The_app_token_is_bound_to_the_connected_account_and_the_cache_to_the_service()
    {
        var settings = new AppSettings();
        Assert.False(CloudSpeech.Connected(settings));
        var identity = new { url = "https://example.invalid", workspace = "one", email = "a@example.invalid" };
        var account = JsonSerializer.SerializeToElement(identity);
        settings.Unknown = new() { ["cloud_account"] = account };
        Assert.True(CloudSpeech.Connected(settings));
        var token = new string('a', 43);
        var bytes = JsonSerializer.SerializeToUtf8Bytes(new object[] { identity, token });
        var cloud = Assert.IsType<CloudSpeech>(CloudSpeech.Parse(account, bytes));
        Assert.Equal("Bearer " + token, cloud.Authorization);
        Assert.Equal(identity.url, cloud.Origin);
        Assert.Null(CloudSpeech.Parse(JsonSerializer.SerializeToElement(identity with { workspace = "two" }), bytes));
        Assert.Null(CloudSpeech.Parse(JsonSerializer.SerializeToElement(identity with { url = "https://other.invalid" }), bytes));
        var adapter = new AssemblyAiTranscriptionEngine(cloud, [], true);
        Assert.Equal(CloudSpeech.Id, adapter.Name);
        Assert.NotEqual(ProviderCache.PathFor("call", "assemblyai", "same"), ProviderCache.PathFor("call", adapter.Name, "same"));
        Assert.DoesNotContain("speech_model", AssemblyAiTranscriptionEngine.RequestBody("handle", true, [], null).Keys);

        string? Reason(bool active, int? limit) => cloud.Reason(JsonSerializer.SerializeToElement(new
        {
            identity.email, identity.workspace, features = new { transcription = active },
            limits = new { transcription_seconds = limit }, usage = new { transcription_seconds = 60 },
        }));
        Assert.Null(Reason(true, null));
        Assert.Null(Reason(true, 61));
        Assert.Equal(CloudSpeech.Exhausted, Reason(true, 60));
        Assert.Equal(CloudSpeech.Inactive, Reason(false, 60));
    }

    [Theory]
    [InlineData(false, false)]
    [InlineData(false, true)]
    [InlineData(true, false)]
    [InlineData(true, true)]
    public void Requests_enable_code_switching_without_changing_channel_or_language_hints(bool hinted, bool stereo)
    {
        var expected = hinted ? new[] { "ru", "en" } : [];
        var body = AssemblyAiTranscriptionEngine.RequestBody("https://example.test/audio.wav", stereo, expected, null);
        using var document = JsonDocument.Parse(JsonSerializer.Serialize(body));
        var root = document.RootElement;
        Assert.True(root.GetProperty("language_detection").GetBoolean());
        Assert.True(root.GetProperty("speaker_labels").GetBoolean());
        Assert.Equal(stereo, root.TryGetProperty("multichannel", out var multichannel) && multichannel.GetBoolean());
        var options = root.GetProperty("language_detection_options");
        Assert.True(options.GetProperty("code_switching").GetBoolean());
        Assert.False(root.TryGetProperty("language_code", out _));
        if (hinted)
        {
            Assert.Equal(expected, options.GetProperty("expected_languages").EnumerateArray().Select(x => x.GetString()));
            Assert.Equal("ru", options.GetProperty("fallback_language").GetString());
        }
        else Assert.False(options.TryGetProperty("expected_languages", out _));
    }
}
