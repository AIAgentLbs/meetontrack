import Foundation

/// keys/meetontrack_cloud, written by cloud_sync.credentials, is [identity, token].
struct CloudSpeech: Sendable {
    static let id = "meetontrack_cloud"
    static let label = "MeetOnTrack Cloud"
    static var unavailable: String {
        localised("Cloud transcription is unavailable.", "Облачная расшифровка недоступна.")
    }
    static var inactive: String {
        localised("An active plan is required.", "Нужна активная подписка.")
    }
    static var exhausted: String {
        localised("All transcription hours are used.", "Часы расшифровки закончились.")
    }

    let origin: URL
    let authorization: String
    let identity: [String: String]

    static var account: [String: String]? {
        guard let identity = Config.current()?["cloud_account"] as? [String: String],
              ["url", "email", "workspace"].allSatisfy({ identity[$0]?.isEmpty == false }) else { return nil }
        return identity
    }

    static func load() -> CloudSpeech? {
        guard let account else { return nil }
        guard let data = try? Data(contentsOf: Config.keysDir.appendingPathComponent(id)) else { return nil }
        return CloudSpeech(account: account, credential: data)
    }

    init?(account: [String: String], credential: Data) {
        guard let pair = try? JSONSerialization.jsonObject(with: credential) as? [Any],
              pair.count == 2, pair[0] as? [String: String] == account,
              let token = pair[1] as? String, token.wholeMatch(of: /[a-zA-Z0-9_-]{43}/) != nil,
              let url = account["url"].flatMap({ URL(string: $0) }),
              let host = url.host, !host.isEmpty, url.user == nil, url.password == nil,
              url.query == nil, url.fragment == nil, url.path.isEmpty,
              url.scheme == "https" || (url.scheme == "http" && ["127.0.0.1", "localhost"].contains(host)),
              account["workspace"]?.isEmpty == false, account["email"]?.isEmpty == false else { return nil }
        origin = url
        authorization = "Bearer " + token
        identity = account
    }

    private final class NoRedirect: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }

    static let session = URLSession(configuration: .ephemeral, delegate: NoRedirect(), delegateQueue: nil)

    func reason() async -> String {
        var request = URLRequest(url: origin.appendingPathComponent("api/account"), timeoutInterval: 10)
        request.setValue(authorization, forHTTPHeaderField: "Authorization")
        guard let (data, response) = try? await Self.session.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return Self.unavailable }
        return reason(data)
    }

    func reason(_ data: Data) -> String {
        struct Account: Decodable {
            struct Features: Decodable { let transcription: Bool }
            struct Usage: Decodable { let transcription_seconds: Int }
            let email: String
            let workspace: String
            let features: Features
            let limits: [String: Int?]
            let usage: Usage
        }
        guard let account = try? JSONDecoder().decode(Account.self, from: data),
              account.email == identity["email"], account.workspace == identity["workspace"],
              let limit = account.limits["transcription_seconds"] else { return Self.unavailable }
        if !account.features.transcription { return Self.inactive }
        if let limit, account.usage.transcription_seconds >= limit { return Self.exhausted }
        return ""
    }
}
