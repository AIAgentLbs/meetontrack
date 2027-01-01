import Foundation

/// Only keep intervals attributable to one remote person. Never keep the tree or roster.
struct CallSpeakers: Sendable {
    struct Turn: Codable, Sendable {
        var start: Int
        var end: Int
        let name: String
    }

    private(set) var turns: [Turn] = []
    private var lastSeen: [Int: Int] = [:]
    private var owners: Set<String> = []

    init(owners: [String] = []) {
        self.owners = Set(owners.map(Self.key))
    }

    private static func key(_ name: String) -> String {
        name.precomposedStringWithCompatibilityMapping.lowercased().split(whereSeparator: \.isWhitespace)
            .joined(separator: " ")
    }

    mutating func record(_ reading: CallWindow?, at milliseconds: Int) {
        let start = milliseconds - 750  // The highlight trails the audio.
        if let last = turns.last, last.end > start {
            guard last.start <= start else { return }
            turns[turns.count - 1].end = start
        }
        guard let reading else { return }
        if let me = reading.me { owners.insert(Self.key(me)) }
        let people = reading.participants
        // A shrinking stage can hide someone with an open microphone.
        let count = people.count + reading.unnamedCount
        lastSeen[count] = start
        lastSeen = lastSeen.filter { start - $0.value < 60_000 }
        let shrank = lastSeen.keys.contains { $0 > count }
        if reading.unnamedSpeaking || (reading.byMute && shrank) { return }
        let others = reading.speaking.filter { !owners.contains(Self.key($0)) }
        let name: String
        if others.count == 1 {
            name = others[0]
        } else if others.isEmpty, count == 2, !shrank,
                  people.filter({ owners.contains(Self.key($0)) }).count == 1,
                  let other = people.first(where: { !owners.contains(Self.key($0)) }) {
            name = other
        } else { return }
        // A stalled reader cannot keep naming new speech.
        if let last = turns.last, last.end == start, last.name == name {
            turns[turns.count - 1].end = start + 2_000
        } else {
            turns.append(Turn(start: start, end: start + 2_000, name: name))
        }
    }

    /// A mark must cover more than half of the line, including gaps in observation.
    static func name(in turns: [Turn], start: Int, end: Int?) -> String? {
        var lower = 0, upper = turns.count
        while lower < upper {
            let mid = (lower + upper) / 2
            if turns[mid].end <= start { lower = mid + 1 } else { upper = mid }
        }
        let stop = max(start + 1, end ?? start)
        var votes: [String: Int] = [:]
        for turn in turns[lower...] {
            if turn.start >= stop { break }
            let overlap = min(turn.end, stop) - max(turn.start, start)
            votes[turn.name, default: 0] += overlap
            if votes[turn.name, default: 0] > (stop - start) / 2 { return turn.name }
        }
        return nil
    }
}
