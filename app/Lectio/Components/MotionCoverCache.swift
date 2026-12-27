import CryptoKit
import Foundation

// Keep one disk copy per clip. The overview and full-screen preview can request
// the same file during a transition, so they share an in-flight download.
actor MotionCoverCache {
    static let shared = MotionCoverCache()
    private let directory: URL
    private let session: URLSession
    private let catalog: [String: String]
    private var pending: [String: Task<URL?, Never>] = [:]

    init(directory: URL = .cachesDirectory.appending(path: "MotionCovers"),
         session: URLSession = URLSession(configuration: .ephemeral),
         manifest: URL? = Bundle.main.url(forResource: "MotionCovers", withExtension: "json")) {
        self.directory = directory
        self.session = session
        if let manifest, let data = try? Data(contentsOf: manifest),
           let entries = try? JSONDecoder().decode([String: String].self, from: data) {
            catalog = entries
        } else {
            catalog = [:]
        }
    }

    func file(for workID: String) async -> URL? {
        guard let digest = catalog[workID] else { return nil }
        if let task = pending[workID] { return await task.value }

        let name = "\(workID).\(digest.prefix(16)).mp4"
        let local = directory.appending(path: name)
        if let data = try? Data(contentsOf: local, options: .mappedIfSafe), Self.matches(data, digest) {
            return local
        }

        let task = Task<URL?, Never> {
            let url = URL(string: "https://books.sandiegotech.org/motion/")!.appending(path: name)
            var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
            request.allowsConstrainedNetworkAccess = false
            do {
                let (data, response) = try await session.data(for: request)
                guard (response as? HTTPURLResponse)?.statusCode == 200,
                      Self.matches(data, digest) else { return nil }
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                try data.write(to: local, options: .atomic)
                return local
            } catch {
                // A missing animation should never block reading or cover inspection.
                return nil
            }
        }
        pending[workID] = task
        let result = await task.value
        pending[workID] = nil
        return result
    }

    private static func matches(_ data: Data, _ digest: String) -> Bool {
        SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined() == digest
    }
}
