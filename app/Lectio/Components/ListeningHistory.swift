import Foundation
import Combine

/// One independent listening position per edition. A text bookmark never moves it.
struct ListeningPlace: Codable, Equatable {
    let section: String
    let recording: String
    let seconds: Double
    let updated: Date
    let finished: Bool
}

@MainActor
final class ListeningHistory: ObservableObject {
    static let shared = ListeningHistory()
    private var cloudChanges: AnyCancellable?
    private let local: UserDefaults
    private let cloud: CloudStore

    init(local: UserDefaults = .standard, cloud: CloudStore = .shared) {
        self.local = local
        self.cloud = cloud
        cloudChanges = NotificationCenter.default.publisher(for: CloudStore.didChangeExternally)
            .receive(on: RunLoop.main).sink { [weak self] _ in self?.objectWillChange.send() }
    }

    private func key(_ book: Audiobook) -> String { "listening.v1." + book.editionId }

    func place(in book: Audiobook) -> ListeningPlace? {
        let k = key(book)
        let latest = [local.data(forKey: k + ".device"), cloud.data(forKey: k)]
            .compactMap { $0 }
            .compactMap { try? JSONDecoder().decode(ListeningPlace.self, from: $0) }
            .max { $0.updated < $1.updated }
        guard let p = latest, let track = book.tracks.first(where: { $0.sectionId == p.section }),
              p.recording == track.sha256, p.seconds >= 0, p.seconds < track.duration else { return nil }
        return p
    }

    // Keep frequent checkpoints on device. Only mirror at pauses, chapter changes
    // and longer intervals so ordinary playback doesn't continuously write iCloud.
    func save(_ book: Audiobook, index: Int, seconds: Double, mirror: Bool, finished: Bool = false) {
        let track = book.tracks[index]
        let place = ListeningPlace(section: track.sectionId, recording: track.sha256,
                                   seconds: max(0, min(seconds, track.duration - 0.01)),
                                   updated: Date(), finished: finished)
        guard let data = try? JSONEncoder().encode(place) else { return }
        let k = key(book)
        local.set(data, forKey: k + ".device")
        if mirror {
            cloud.set(data, forKey: k)
            objectWillChange.send()
        }
    }
}
