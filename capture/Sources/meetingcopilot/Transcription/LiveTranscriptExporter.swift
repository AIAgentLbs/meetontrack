import Foundation

/// A deliberately small, local-only bridge from the in-memory live transcript
/// to the copilot UI. The file contains no audio or credentials
/// and is replaced atomically so readers never observe half-written JSON.
actor LiveTranscriptExporter {
    struct Context: Sendable {
        let meetingID: String
        let title: String
        let startedAt: Date
        let remoteAttendees: [String]
        let meetingLink: String?
        let oneToOneRemoteSpeaker: String?
        var recordingDirectory: String? = nil
    }

    private struct Segment: Encodable {
        let source: String
        let timestamp: String
        let endTimestamp: String?
        let text: String
        let provisional: Bool
        let voiceID: String?
        let speaker: String?
        let speakerConfidence: String?

        enum CodingKeys: String, CodingKey {
            case source, timestamp, text, provisional
            case endTimestamp = "end_timestamp"
            case voiceID = "voice_id"
            case speaker
            case speakerConfidence = "speaker_confidence"
        }
    }

    private struct Payload: Encodable {
        let version: Int
        let source: String
        let meetingID: String
        let title: String
        let status: String
        let statusReason: String
        let startedAt: String
        let updatedAt: String
        let remoteAttendees: [String]
        let meetingLink: String?
        let segments: [Segment]
        let captureWarnings: [LiveTranscriptionCoordinator.CaptureWarning]
        let recordingDirectory: String?
        let recognitionProgressAt: String?
        let recoveryAttempts: Int

        enum CodingKeys: String, CodingKey {
            case version, source, title, status, segments
            case statusReason = "status_reason"
            case meetingID = "meeting_id"
            case startedAt = "started_at"
            case updatedAt = "updated_at"
            case remoteAttendees = "remote_attendees"
            case meetingLink = "meeting_link"
            case captureWarnings = "capture_warnings"
            case recordingDirectory = "recording_dir"
            case recognitionProgressAt = "recognition_progress_at"
            case recoveryAttempts = "recovery_attempts"
        }
    }

    private let destination: URL
    private let encoder: JSONEncoder

    init(destination: URL? = nil) {
        self.destination = destination
            ?? FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent(".local/share/meeting-copilot/meeting-copilot-live.json")
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        self.encoder = encoder
    }

    func publish(_ snapshot: LiveTranscriptionCoordinator.Snapshot, context: Context) {
        let now = Date()
        // A short reply can start and finish within the same second.
        let speechTime = ISO8601DateFormatter()
        speechTime.formatOptions.insert(.withFractionalSeconds)
        let segments = snapshot.entries.compactMap { entry -> Segment? in
            guard case .speech(let block) = entry else { return nil }
            let calendar = block.speaker == .them ? context.oneToOneRemoteSpeaker : nil
            let speaker = calendar ?? snapshot.windowName(for: block)
            return Segment(
                source: block.speaker == .you ? "microphone" : "system",
                timestamp: speechTime.string(from: context.startedAt.addingTimeInterval(
                    Double(block.startMilliseconds) / 1000
                )),
                endTimestamp: block.endMilliseconds.map {
                    speechTime.string(from: context.startedAt.addingTimeInterval(Double($0) / 1000))
                },
                text: block.text,
                provisional: block.isProvisional,
                voiceID: block.voiceID.map { "remote-\($0 + 1)" },
                speaker: speaker,
                speakerConfidence: calendar != nil ? "calendar-one-on-one" : (speaker != nil ? "call-window" : nil)
            )
        }
        let payload = Payload(
            version: 1,
            source: "meeting-copilot",
            meetingID: context.meetingID,
            title: context.title,
            status: Self.status(snapshot),
            statusReason: Self.reason(snapshot),
            startedAt: Self.iso(context.startedAt),
            updatedAt: Self.iso(now),
            remoteAttendees: context.remoteAttendees,
            meetingLink: context.meetingLink,
            segments: segments,
            captureWarnings: snapshot.captureWarnings,
            recordingDirectory: context.recordingDirectory,
            recognitionProgressAt: snapshot.recognitionProgressAt.map(Self.iso),
            recoveryAttempts: snapshot.recoveryAttempts
        )

        do {
            let parent = destination.deletingLastPathComponent()
            try FileManager.default.createDirectory(
                at: parent,
                withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700]
            )
            let data = try encoder.encode(payload)
            try data.write(to: destination, options: .atomic)
            try FileManager.default.setAttributes(
                [.posixPermissions: 0o600], ofItemAtPath: destination.path)
        } catch {
            FileHandle.standardError.write(Data(
                "live transcript export failed: \(error)\n".utf8
            ))
        }
    }

    private static func status(_ snapshot: LiveTranscriptionCoordinator.Snapshot) -> String {
        guard snapshot.isRecording else { return "finished" }
        switch snapshot.status {
        case .idle: return "idle"
        case .paused: return "paused"
        case .loading: return "loading"
        case .live: return "recording"
        case .unavailable: return "unavailable"
        case .overloaded: return "overloaded"
        case .error: return "error"
        }
    }

    private static func reason(_ snapshot: LiveTranscriptionCoordinator.Snapshot) -> String {
        switch snapshot.status {
        case .unavailable(let reason), .error(let reason): return reason
        default: return ""
        }
    }

    private static func iso(_ date: Date) -> String {
        ISO8601DateFormatter().string(from: date)
    }
}
