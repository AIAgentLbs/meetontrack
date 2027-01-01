import Foundation
import Testing

@testable import meetingcopilot

struct CloudSpeechTests {
    private let identity = ["url": "https://example.invalid", "workspace": "one", "email": "a@example.invalid"]
    private let token = String(repeating: "a", count: 43)

    @Test func credentialIsBoundToTheAccount() throws {
        let data = try JSONSerialization.data(withJSONObject: [identity, token] as [Any])
        let cloud = try #require(CloudSpeech(account: identity, credential: data))
        #expect(cloud.authorization == "Bearer " + token)
        for key in identity.keys {
            var changed = identity
            changed[key] = "different"
            #expect(CloudSpeech(account: changed, credential: data) == nil)
        }
        var insecure = identity
        insecure["url"] = "http://example.invalid"
        let unsafe = try JSONSerialization.data(withJSONObject: [insecure, token] as [Any])
        #expect(CloudSpeech(account: insecure, credential: unsafe) == nil)
    }

    @Test func catalogueAndLimits() throws {
        let data = try JSONSerialization.data(withJSONObject: [identity, token] as [Any])
        let cloud = try #require(CloudSpeech(account: identity, credential: data))
        #expect(STTCatalog.managedCloud(reason: nil) == nil)
        func reason(_ active: Bool, _ limit: Any) throws -> String {
            let account: [String: Any] = [
                "workspace": "one", "email": "a@example.invalid", "features": ["transcription": active],
                "limits": ["transcription_seconds": limit], "usage": ["transcription_seconds": 60],
            ]
            return cloud.reason(try JSONSerialization.data(withJSONObject: account))
        }
        #expect(try reason(false, 60) == CloudSpeech.inactive)
        #expect(try reason(true, 60) == CloudSpeech.exhausted)
        #expect(try reason(true, 61) == "")
        #expect(try reason(true, NSNull()) == "")
        for problem in [CloudSpeech.inactive, CloudSpeech.exhausted, ""] {
            let entry = try #require(STTCatalog.managedCloud(reason: problem))
            #expect(entry["available"] as? Bool == problem.isEmpty)
            #expect(entry["reason"] as? String == problem)
            #expect(entry["needs_key"] as? Bool == false)
        }
    }

    @Test func cloudUsesNoProviderModelOrDirectCache() throws {
        let choice = STTChoice(engine: CloudSpeech.id, model: CloudSpeech.label, language: "auto")
        #expect(STTChoice.parse(choice.json).0 == choice)
        let body = AssemblyAIEngine.requestBody(audioURL: "handle", model: nil, language: choice.language)
        #expect(body["speech_models"] == nil)
        #expect(body["language_detection"] as? Bool == true)
        let audio = URL(fileURLWithPath: "/meeting/audio.m4a")
        let direct = AssemblyAIEngine.cacheURL(for: audio, model: choice.model, language: choice.language)
        let managed = AssemblyAIEngine.cacheURL(for: audio, model: choice.model, language: choice.language, engine: choice.engine)
        #expect(direct != managed)
        let local = STTChoice(engine: STTChoice.localEngine, model: "chosen", language: "ru")
        #expect(STTChoice.localFallback(in: ["stt": ["local_choice": local.json]]) == local)
        #expect(STTChoice.localFallback(in: ["stt": ["local_choice": choice.json]]) == nil)
        #expect(STTChoice.localFallback(in: [:], installed: []) == nil)
    }
}
