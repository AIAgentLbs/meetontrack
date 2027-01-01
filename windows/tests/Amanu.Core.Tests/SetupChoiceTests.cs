using Amanu.Core.Configuration;
using Amanu.Core.Processing;

namespace Amanu.Core.Tests;

public sealed class SetupChoiceTests
{
    [Theory]
    [InlineData(false, false, false, "auto")]
    [InlineData(true, false, true, "openai")]
    [InlineData(false, true, true, "whisper")]
    [InlineData(true, true, true, "auto")]
    public void Switches_are_written_in_the_engine_vocabulary(bool cloud, bool local, bool enabled, string engine)
    {
        var choice = new SetupChoice(cloud, local, "openai", "whisper");
        Assert.Equal(enabled, choice.Enabled);
        Assert.Equal(engine, choice.Engine);
    }

    [Theory]
    [InlineData(true, "assemblyai", true, false)]
    [InlineData(true, "gigaam", false, true)]
    [InlineData(true, "auto", true, true)]
    [InlineData(true, "something-else", true, true)]
    [InlineData(false, "auto", false, false)]
    public void Stored_engine_restores_the_same_switches(bool enabled, string engine, bool cloud, bool local)
    {
        var choice = SetupChoice.Read(enabled, engine, "assemblyai", "parakeet");
        Assert.Equal(cloud, choice.Cloud);
        Assert.Equal(local, choice.Local);
    }

    [Fact]
    public void Subscriber_choice_uses_the_configured_local_model_only_when_enabled()
    {
        const string cloud = TranscriptionSettings.MeetOnTrackCloud;
        var settings = new TranscriptionSettings();
        new SetupChoice(true, true, cloud, "whisper").ApplyTo(settings);
        var choice = SetupChoice.Read(settings.Enabled, settings.Engine, settings.Cloud, settings.LocalEngine);
        Assert.Equal(cloud, choice.Provider);
        Assert.Equal("MeetOnTrack Cloud", EngineResolver.DisplayName(choice.Provider));
        Assert.Equal(new EnginePlan(cloud, "whisper", null),
            EngineResolver.Plan(choice.Engine, choice.Provider, choice.LocalEngine, _ => true, _ => true));
        Assert.Equal(new EnginePlan(null, "whisper", null),
            EngineResolver.Plan(choice.Engine, choice.Provider, choice.LocalEngine, _ => false, _ => true));
        var disconnected = EngineResolver.Plan(cloud, choice.Provider, choice.LocalEngine, _ => false, _ => true);
        Assert.False(disconnected.Usable);
        Assert.Equal(EngineResolver.CloudUnavailable, disconnected.Missing);
    }

    [Fact]
    public void A_named_engine_is_also_the_card_that_is_selected()
    {
        var choice = SetupChoice.Read(true, "gigaam", "openai", "parakeet");
        Assert.Equal("gigaam", choice.LocalEngine);
        Assert.Equal("openai", choice.Provider);
    }
}
