using Amanu.App;
using Amanu.Core.Configuration;
using Amanu.Core.Processing;
using Xunit;

namespace Amanu.Live.Tests;

/// <summary>MEETONTRACK-254, MEETONTRACK-260: a failed or stalled cloud can fall back to a ready local engine.</summary>
public sealed class CloudFallbackTests
{
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task Cloud_failure_publishes_and_logs_the_local_fallback(bool timeout)
    {
        await WithCoordinatorAsync(new Engine("parakeet", hang: false), async (processor, audio) =>
        {
            var statuses = new List<ProcessingStatus>();
            processor.StatusChanged += (_, status) => statuses.Add(status);
            var transcript = await processor.RunPlanAsync(new EnginePlan("assemblyai", "parakeet", null), audio,
                _ => new Engine("assemblyai", hang: timeout, fail: !timeout), AppSettings.CreateConservative(audio.Directory),
                TimeSpan.FromMilliseconds(200), CancellationToken.None);
            Assert.Equal("parakeet", transcript.Engine);
            var fallback = Assert.Single(statuses);
            Assert.Equal("transcribing", fallback.Stage);
            Assert.True(fallback.IsBusy);
            Assert.Contains("transcribing on this computer", fallback.Message);
            var log = await File.ReadAllTextAsync(Path.Combine(audio.Directory, "transcribe.log"));
            Assert.Contains("assemblyai → parakeet", log);
            Assert.Contains("transcribing on this computer", log);
        });
    }

    [Fact]
    public async Task Cloud_timeout_without_a_local_model_still_offers_Finish()
    {
        await WithCoordinatorAsync(new Engine("local", hang: false), async (processor, audio) =>
        {
            var stalled = await Assert.ThrowsAsync<TimeoutException>(() => processor.RunPlanAsync(
                new EnginePlan("assemblyai", null, null), audio, name => new Engine(name, hang: true),
                AppSettings.CreateConservative(audio.Directory), TimeSpan.FromMilliseconds(200), CancellationToken.None));
            Assert.Contains("Press Finish", stalled.Message);
        });
    }

    [Fact]
    public async Task Subscriber_failures_fall_back_or_defer_without_spending_an_attempt()
    {
        await WithCoordinatorAsync(new Engine("whisper", hang: false), async (processor, audio) =>
        {
            var settings = AppSettings.CreateConservative(audio.Directory);
            var plan = new EnginePlan(CloudSpeech.Id, "whisper", null);
            var transcript = await processor.RunPlanAsync(plan, audio,
                _ => throw new ProcessingFailure(FailureKind.Environmental, CloudSpeech.Exhausted),
                settings, TimeSpan.FromMinutes(1), CancellationToken.None);
            Assert.Equal("whisper", transcript.Engine);
            foreach (var error in new Exception[] { new TimeoutException(), new ProcessingFailure(FailureKind.Recording, "error") })
            {
                var deferred = await Assert.ThrowsAsync<ProcessingFailure>(() => processor.RunPlanAsync(
                    plan with { Local = null }, audio, _ => throw error, settings, TimeSpan.FromMinutes(1), CancellationToken.None));
                Assert.Equal(FailureKind.Environmental, deferred.Kind);
            }
        });
    }

    [Fact]
    public async Task Engine_past_the_watchdog_limit_is_a_failure_not_a_hang()
    {
        await WithCoordinatorAsync(new Engine("parakeet", hang: true), async (processor, audio) =>
        {
            var stalled = await Assert.ThrowsAsync<TimeoutException>(() => processor.RunPlanAsync(
                new EnginePlan(null, "parakeet", null), audio, _ => throw new InvalidOperationException("no cloud"),
                AppSettings.CreateConservative(audio.Directory), TimeSpan.FromMilliseconds(200), CancellationToken.None));
            Assert.Contains("did not finish", stalled.Message);
        });
    }

    private static async Task WithCoordinatorAsync(Engine local, Func<ProcessingCoordinator, SessionAudio, Task> test)
    {
        var root = Path.Combine(Path.GetTempPath(), "amanu-fallback-tests", Guid.NewGuid().ToString("N"));
        var directory = Path.Combine(root, "meeting");
        Directory.CreateDirectory(directory);
        using var http = new HttpClient();
        var processor = new ProcessingCoordinator(() => AppSettings.CreateConservative(root), () => true, new SecretStore(),
            new ModelManager(root, http, root), http, (_, _) => local);
        try
        {
            await test(processor, new SessionAudio(directory, "Test meeting", null, null, Path.Combine(directory, "source.wav"), 0, 0));
        }
        finally
        {
            await processor.DisposeAsync();
            Directory.Delete(root, recursive: true);
        }
    }

    private sealed class Engine(string name, bool hang, bool fail = false) : ITranscriptionEngine
    {
        public string Name => name;

        public async Task<TranscriptDocument> TranscribeAsync(SessionAudio audio, CancellationToken cancellationToken)
        {
            if (fail) throw ProcessingFailure.FromHttp("AssemblyAI", null, "Error while copying content to a stream.");
            if (hang) await Task.Delay(Timeout.Infinite, cancellationToken);
            return new(name, name, DateTimeOffset.UtcNow, [new(0, 1000, "Hello from Alice Example", "0")]);
        }
    }
}
