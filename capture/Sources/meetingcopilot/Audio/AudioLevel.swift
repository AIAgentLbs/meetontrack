import AVFoundation
import Foundation

/// Peak level of a captured buffer, used for two things: knowing when a track
/// last carried actual speech (the silence backstop that ends a runaway
/// auto-recording) and muting a track while paused.
/// How the two tracks are written while recording.
///
/// Linear PCM, not AAC, and the reason is the whole point of the program.
/// AAC is variable-bitrate, so a CAF holding it is undecodable until its packet
/// table is written — at close. Kill the process mid-meeting and every byte on
/// disk is unreadable: `Missing packet table. It is required when block size or
/// frame size are variable.` Measured, not theorized (2026.08.17: 99 KB of AAC
/// on disk, zero seconds recoverable).
///
/// PCM has no packet table. Frames are fixed size, so whatever reached the disk
/// is decodable, and a stale chunk size in the header is arithmetic to repair.
/// The cost is about 1 GB per hour across both tracks, held only until the
/// transcript exists — TrackCompressor then turns each track into AAC and
/// deletes the PCM.
enum AudioFormats {
    /// 16-bit little-endian PCM at the device's own rate. 16 bits because the
    /// difference from 24 or float is inaudible under speech and halves the
    /// bytes at risk; the native rate because resampling in the capture
    /// callback is a second thing that can go wrong during a meeting.
    static func pcmSettings(sampleRate: Double, channels: AVAudioChannelCount) -> [String: Any] {
        [
            AVFormatIDKey: kAudioFormatLinearPCM,
            AVSampleRateKey: sampleRate,
            AVNumberOfChannelsKey: channels,
            AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false,
            AVLinearPCMIsBigEndianKey: false,
            AVLinearPCMIsNonInterleaved: false,
        ]
    }
}

enum AudioLevel {
    /// Roughly −40 dBFS. Above the noise floor of a quiet room, below any
    /// speech worth transcribing — the same threshold mygranola settled on
    /// after measuring empty rooms.
    static let speechThreshold: Float = 0.01

    /// −60 dBFS: the line between a call track that carries sound and one
    /// that doesn't. A process tap that stops delivering the call app's audio
    /// does not always go to digital zero — on 2026-10-21 a 53-minute Zoom
    /// call spent 39 minutes at a −92 dBFS floor while the earbuds played the
    /// speaker at −20 dB RMS. Anything that faint is no evidence the tap works.
    static let audibleFloor: Float = 0.001

    /// The Windows live decoder's −80 dBFS floor. A soft mic reply can be
    /// quieter than the system tap's audible floor.
    static let micAudibleFloor: Float = 0.0001

    /// Absolute peak on the requested channel or across all channels, or nil when the buffer's sample
    /// format isn't one we can read.
    ///
    /// nil is deliberately distinct from 0: callers use it to disable the
    /// silence backstop rather than to conclude "silent". A format we can't
    /// measure would otherwise look exactly like a dead-quiet meeting and stop
    /// the recording ten minutes in.
    static func peak(of buffer: AVAudioPCMBuffer, channel: Int? = nil) -> Float? {
        let frames = Int(buffer.frameLength)
        guard frames > 0 else { return 0 }
        let channels = Int(buffer.format.channelCount)
        if let channel, !(0..<channels).contains(channel) { return nil }
        let selected = channel.map { $0..<($0 + 1) } ?? (0..<channels)

        if let data = buffer.floatChannelData {
            var peak: Float = 0
            for channel in selected {
                let samples = data[channel]
                for i in 0..<frames {
                    guard samples[i].isFinite else { return nil }
                    peak = max(peak, abs(samples[i]))
                }
            }
            return peak
        }
        if let data = buffer.int16ChannelData {
            var peak = 0
            for channel in selected {
                let samples = data[channel]
                for i in 0..<frames { peak = max(peak, abs(Int(samples[i]))) }
            }
            return Float(peak) / Float(Int16.max)
        }
        return nil
    }

    /// Whether every sample of an audio file stays below `floor`. Streams the
    /// file and stops at the first louder sample, so a real recording costs
    /// its first second. nil when the file cannot be read or measured.
    static func fileStaysBelow(_ floor: Float, url: URL) -> Bool? {
        guard let file = try? AVAudioFile(forReading: url),
              let buffer = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: 1 << 16)
        else { return nil }
        return fileStaysBelow(floor, file: file, buffer: buffer, until: file.length)
    }

    static func fileStaysBelow(
        _ floor: Float, file: AVAudioFile, buffer: AVAudioPCMBuffer,
        until end: AVAudioFramePosition, channel: Int? = nil
    ) -> Bool? {
        while file.framePosition < end {
            let count = min(end - file.framePosition, AVAudioFramePosition(buffer.frameCapacity))
            do { try file.read(into: buffer, frameCount: AVAudioFrameCount(count)) } catch { return nil }
            guard buffer.frameLength > 0, let peak = peak(of: buffer, channel: channel) else { return nil }
            if peak >= floor { return false }
        }
        return true
    }

    /// A zeroed buffer with the same format and length — what gets written
    /// while a session is paused, so the file keeps growing on the wall clock
    /// and every timestamp after the pause stays true.
    static func silence(like buffer: AVAudioPCMBuffer) -> AVAudioPCMBuffer? {
        guard let silent = AVAudioPCMBuffer(
            pcmFormat: buffer.format,
            frameCapacity: buffer.frameLength
        ) else { return nil }
        silent.frameLength = buffer.frameLength

        let frames = Int(buffer.frameLength)
        let channels = Int(buffer.format.channelCount)
        if let data = silent.floatChannelData {
            for channel in 0..<channels { data[channel].update(repeating: 0, count: frames) }
        } else if let data = silent.int16ChannelData {
            for channel in 0..<channels { data[channel].update(repeating: 0, count: frames) }
        } else if let data = silent.int32ChannelData {
            for channel in 0..<channels { data[channel].update(repeating: 0, count: frames) }
        } else {
            // Unknown sample format: writing a buffer of uninitialized memory
            // would be worse than writing nothing at all.
            return nil
        }
        return silent
    }
}
