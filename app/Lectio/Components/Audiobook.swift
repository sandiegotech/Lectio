import AVFoundation
import CryptoKit
import MediaPlayer
import SwiftUI

// The app ships only the small, reviewed catalog. Request audio on explicit playback.
struct Audiobook: Decodable {
    struct Track: Decodable {
        struct Mark: Decodable {
            let segmentId: String
            let t: Double
        }
        let sectionId, title, file, sha256, textSha256: String
        let bytes: Int
        let duration: Double
        let marks: [Mark]
    }
    let workId, editionId, narrator, description: String
    let preview: Bool
    let notesURL: URL
    let tracks: [Track]

    var directory: URL {
        URL.cachesDirectory.appending(path: "LectioAudio").appending(path: workId)
    }

    private static let catalog: [Self] = {
        guard let url = Bundle.main.url(forResource: "LectioAudio", withExtension: "json"),
              let data = try? Data(contentsOf: url) else { return [] }
        return (try? JSONDecoder().decode([Self].self, from: data)) ?? []
    }()

    static func installed(for work: Work) -> Self? {
        catalog.first { $0.workId == work.id && work.editionIds.contains($0.editionId) && !$0.tracks.isEmpty }
    }

    var lengthLabel: String {
        let minutes = Int((tracks.reduce(0) { $0 + $1.duration } / 60).rounded())
        return minutes >= 60 ? "\(minutes / 60) hr \(minutes % 60) min" : "\(minutes) min"
    }

    func file(for track: Track) async throws -> URL {
        let local = directory.appending(path: track.sha256 + ".m4a")
        let files = FileManager.default
        func matches(_ url: URL) -> Bool {
            guard let bytes = try? Data(contentsOf: url, options: .mappedIfSafe),
                  bytes.count == track.bytes else { return false }
            return SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined() == track.sha256
        }
        if matches(local) { return local }
        try Task.checkCancellation()
        let url = URL(string: "https://books.sandiegotech.org/audio/")!.appending(path: track.file)
        let (temp, response) = try await URLSession.shared.download(from: url)
        defer { try? files.removeItem(at: temp) }
        try Task.checkCancellation()
        guard (response as? HTTPURLResponse)?.statusCode == 200, matches(temp)
        else { throw URLError(.cannotDecodeContentData) }
        try files.createDirectory(at: directory, withIntermediateDirectories: true)
        if files.fileExists(atPath: local.path) {
            _ = try files.replaceItemAt(local, withItemAt: temp)
        } else {
            try files.moveItem(at: temp, to: local)
        }
        return local
    }
}

private func clockLabel(_ time: Double) -> String {
    String(format: "%d:%02d", Int(time) / 60, Int(time) % 60)
}

struct ContinueListening: View {
    let works: [Work]
    let pal: Palette
    @ObservedObject private var history = ListeningHistory.shared

    var body: some View {
        let candidates = works.compactMap { work -> (book: Audiobook, title: String, date: Date)? in
            guard let book = Audiobook.installed(for: work) else { return nil }
            let place = history.place(in: book)
            guard place != nil || work.id == works.first?.id else { return nil }
            return (book, work.title, place?.updated ?? .distantPast)
        }
        if let selected = candidates.max(by: { $0.date < $1.date }) {
            AudiobookLink(book: selected.book, pal: pal, shelfTitle: selected.title)
        }
    }
}

struct AudiobookLink: View {
    let book: Audiobook
    let pal: Palette
    var sectionId: String? = nil
    var shelfTitle: String? = nil
    @ObservedObject private var history = ListeningHistory.shared
    @EnvironmentObject private var library: Library
    @EnvironmentObject private var reading: ReadingState

    var body: some View {
        let place = history.place(in: book)
        let saved = place?.finished == true ? nil : place
        let target = sectionId ?? saved?.section
        let index = book.tracks.firstIndex { $0.sectionId == target } ?? 0
        let track = book.tracks[index]
        let continuing = saved?.section == track.sectionId
        let seconds = continuing ? saved?.seconds ?? 0 : 0
        let action = continuing ? "Resume" : (place?.finished == true ? "Listen again" : "Listen")
        let label = shelfTitle.map { "\(action) · \($0)" } ?? "\(action) · \(track.title)"
        let extent = book.preview ? "Sample" : "\(book.tracks.count) books"
        let detail = continuing
            ? "\(shelfTitle == nil ? "" : track.title + " · ")\(clockLabel(seconds)) of \(clockLabel(track.duration.rounded()))"
            : (sectionId == nil ? "\(extent) · \(book.lengthLabel) · AI narration" : book.narrator)
        Button {
            AudiobookPlayer.shared.listen(book, from: sectionId == nil ? nil : track.marks.first?.segmentId,
                                          library: library, reading: reading)
            AudiobookPlayer.shared.show()
        } label: {
            HStack(spacing: 13) {
                Image(systemName: "headphones").font(.title3).foregroundStyle(pal.accent)
                VStack(alignment: .leading, spacing: 5) {
                    Text(label).font(.system(.headline, design: .serif)).foregroundStyle(pal.ink)
                    Text(detail).font(.caption.monospacedDigit()).foregroundStyle(pal.inkSoft)
                    if continuing {
                        ProgressView(value: seconds, total: track.duration).tint(pal.accent)
                            .accessibilityLabel("Chapter progress")
                    }
                }
                Spacer(minLength: 0)
                Image(systemName: "play.circle.fill").font(.title).foregroundStyle(pal.accent)
            }
            .padding(15)
            .background(pal.rail, in: RoundedRectangle(cornerRadius: 12))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("audiobook.open")
        #if DEBUG
        .onAppear {
            if shelfTitle == nil && sectionId == nil && ProcessInfo.processInfo.environment["LECTIO_DEBUG_AUDIO"] != nil {
                AudiobookPlayer.shared.listen(book, library: library, reading: reading)
                AudiobookPlayer.shared.show()
            }
        }
        #endif
    }
}

/// What the reader watches. It changes once a paragraph, not four times a second,
/// so the page is not laid out again on every tick of the clock.
@MainActor
final class ReadAlong: ObservableObject {
    @Published fileprivate(set) var workId: String?
    @Published fileprivate(set) var editionId: String?
    @Published fileprivate(set) var segmentId: String?
    @Published fileprivate(set) var playing = false
    /// Bumped when the reader should bring the spoken paragraph back on screen.
    @Published fileprivate(set) var recenter = 0
}

/// One player for the whole app. It owns the audio, the checkpoint and the lock
/// screen controls, so listening carries on when the sheet closes, the reader
/// opens or the phone locks. The sheet and the mini bar only read its state.
@MainActor
final class AudiobookPlayer: NSObject, ObservableObject, AVAudioPlayerDelegate {
    static let shared = AudiobookPlayer()
    @Published private(set) var book: Audiobook?
    @Published private(set) var index = 0
    @Published private(set) var time = 0.0
    @Published private(set) var playing = false
    @Published private(set) var paragraphs: [String] = []
    @Published private(set) var failure: String?
    @Published private(set) var completed = false
    @Published private(set) var title = ""
    /// A book to open at the spoken paragraph; the home screen's stack takes it.
    @Published var route: ReaderRoute?
    let cursor = ReadAlong()
    /// The book whose reader is on screen, so the bar can tell "scroll there" from "open it".
    var readerWorkId: String?
    private var pendingStart: Double?
    var track: Audiobook.Track? {
        guard let book, book.tracks.indices.contains(index) else { return nil }
        return book.tracks[index]
    }
    var active: Int { track?.marks.lastIndex { $0.t <= time } ?? 0 }
    private var player: AVAudioPlayer?
    private var loading: Task<Void, Never>?
    private var ticker: Task<Void, Never>?
    private var lastSaved = 0.0
    private var lastMirrored = 0.0
    private var interrupted = false
    private let history = ListeningHistory.shared
    private var commands: [(MPRemoteCommand, Any)] = []
    private var observers: [NSObjectProtocol] = []
    private weak var library: Library?
    private weak var reading: ReadingState?

    override init() {
        super.init()
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] note in
            let began = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt == AVAudioSession.InterruptionType.began.rawValue
            let options = note.userInfo?[AVAudioSessionInterruptionOptionKey] as? UInt ?? 0
            let resume = AVAudioSession.InterruptionOptions(rawValue: options).contains(.shouldResume)
            Task { @MainActor in self?.interruption(began: began, resume: resume) }
        })
        observers.append(center.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { [weak self] note in
            let unplugged = note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt == AVAudioSession.RouteChangeReason.oldDeviceUnavailable.rawValue
            Task { @MainActor in if unplugged, self?.playing == true { self?.pause() } }
        })
    }

    /// Start listening: from a paragraph when one is given, otherwise from the saved
    /// place. A chapter that is already loaded moves to the paragraph and keeps playing.
    func listen(_ book: Audiobook, from segmentId: String? = nil, library: Library, reading: ReadingState) {
        self.library = library
        self.reading = reading
        var target = 0
        var start: Double?
        if let segmentId,
           let n = book.tracks.firstIndex(where: { $0.marks.contains { $0.segmentId == segmentId } }) {
            target = n
            start = book.tracks[n].marks.first { $0.segmentId == segmentId }?.t
        } else if let place = history.place(in: book), !place.finished,
                  let n = book.tracks.firstIndex(where: { $0.sectionId == place.section }) {
            target = n
        }
        if self.book?.editionId == book.editionId, index == target, player != nil {
            if let start { seek(start) }
            if !playing { play() }
            return
        }
        stop()
        self.book = book
        index = target
        pendingStart = start
        title = library.work(id: book.workId)?.title ?? book.narrator
        sync()
        load()
    }

    /// Move to a paragraph of the book that is loaded. False when it was not recorded.
    @discardableResult
    func jump(to segmentId: String) -> Bool {
        guard let book, let library, let reading,
              book.tracks.contains(where: { $0.marks.contains { $0.segmentId == segmentId } }) else { return false }
        listen(book, from: segmentId, library: library, reading: reading)
        return true
    }

    /// Bring the spoken paragraph in front of the reader: scroll to it when the book
    /// is open, open the book at it when it is not.
    func show() {
        guard let book else { return }
        if readerWorkId == book.workId { cursor.recenter += 1 }
        else { route = ReaderRoute(workId: book.workId, target: .edition(book.editionId)) }
    }

    private func sync() {
        let segment = player == nil ? nil : track.flatMap { $0.marks.indices.contains(active) ? $0.marks[active].segmentId : nil }
        if cursor.workId != book?.workId { cursor.workId = book?.workId }
        if cursor.editionId != book?.editionId { cursor.editionId = book?.editionId }
        if cursor.segmentId != segment { cursor.segmentId = segment }
        if cursor.playing != playing { cursor.playing = playing }
    }

    func reload() { load() }

    private func load() {
        loading?.cancel()
        loading = Task { [weak self] in
            // A chapter can end while the phone is locked: hold the app awake to start the next.
            let hold = UIApplication.shared.beginBackgroundTask()
            await self?.prepare()
            UIApplication.shared.endBackgroundTask(hold)
        }
    }

    private func prepare() async {
        failure = nil
        guard let book, let track, let library else { return }
        let sectionID = track.sectionId
        guard let section = library.edition(book.editionId)?.sections.first(where: { $0.id == sectionID }) else {
            failure = "The recorded section is missing from this edition."
            return
        }
        let text = Dictionary(uniqueKeysWithValues: section.segments.map { ($0.id, $0.text) })
        let lines = track.marks.compactMap { text[$0.segmentId] }
        let digest = SHA256.hash(data: Data(lines.joined(separator: "\n\n").utf8))
        guard !lines.isEmpty, lines.count == track.marks.count,
              digest.map({ String(format: "%02x", $0) }).joined() == track.textSha256 else {
            failure = "The recording and this edition no longer match."
            return
        }
        do {
            let url = try await book.file(for: track)
            guard !Task.isCancelled, self.track?.sha256 == track.sha256 else { return }
            let audio = try AVAudioPlayer(contentsOf: url)
            guard abs(audio.duration - track.duration) < 0.5 else {
                failure = "The chapter has an unexpected duration."
                return
            }
            player = audio
            audio.delegate = self
            let saved = history.place(in: book)
            time = pendingStart ?? (saved?.section == sectionID && saved?.finished == false ? saved?.seconds ?? 0 : 0)
            pendingStart = nil
            audio.currentTime = time
            paragraphs = lines
            installControls()
            play()
            sync()
            if playing {
                reading?.markOpened(book.workId)
                save()
            }
            // Fetch the next chapter now, so it can start without the network.
            if book.tracks.indices.contains(index + 1) {
                let next = book.tracks[index + 1]
                Task.detached(priority: .utility) { _ = try? await book.file(for: next) }
            }
        } catch {
            if !Task.isCancelled { failure = "Check your connection and try downloading this chapter again." }
        }
    }

    private func tick() {
        guard playing, let audio = player, audio.isPlaying else { return }
        time = audio.currentTime
        sync()
        if abs(time - lastSaved) >= 2 { save(mirror: abs(time - lastMirrored) >= 45) }
    }

    func save(mirror: Bool = true) {
        guard let book, let audio = player, !completed else { return }
        time = audio.currentTime
        lastSaved = time
        if mirror { lastMirrored = time }
        history.save(book, index: index, seconds: time, mirror: mirror)
    }

    func seek(_ seconds: Double, commit: Bool = true) {
        guard let track, let audio = player else { return }
        completed = false
        time = min(track.duration - 0.01, max(0, seconds))
        audio.currentTime = time
        sync()
        if commit { save(); updateNowPlaying() }
    }

    func play() {
        guard let track, let audio = player else { return }
        if completed || time >= track.duration - 0.05 { seek(0) }
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.playback, mode: .spokenAudio)
            try session.setActive(true)
            playing = audio.play()
            interrupted = false
            if playing { startTicker() } else { failure = "Playback could not start." }
            sync()
            updateNowPlaying()
        } catch { failure = "Playback could not start." }
    }

    func pause() {
        guard let audio = player else { return }
        audio.pause()
        playing = false
        ticker?.cancel()
        sync()
        save()
        updateNowPlaying()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    func toggle() {
        if player == nil { if failure != nil { load() } }   // a failed download: try it again
        else if playing { pause() } else { play() }
    }

    func changeTrack(_ next: Int) {
        guard let book, index != next, book.tracks.indices.contains(next) else { return }
        stop()
        index = next
        load()
    }

    /// End listening and put the mini bar away. The saved place stays.
    func close() {
        stop()
        book = nil
        sync()
        for (command, token) in commands { command.removeTarget(token) }
        commands.removeAll()
        MPNowPlayingInfoCenter.default().nowPlayingInfo = nil
    }

    private func stop() {
        if playing { pause() }
        loading?.cancel()
        ticker?.cancel()
        player?.delegate = nil
        player = nil
        time = 0
        paragraphs = []
        completed = false
        failure = nil
        pendingStart = nil
        sync()
    }

    private func startTicker() {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(250))
                guard let self, self.playing, !Task.isCancelled else { return }
                self.tick()
            }
        }
    }

    private func interruption(began: Bool, resume: Bool) {
        if began {
            guard playing else { return }
            pause()
            interrupted = true
        } else if interrupted {
            interrupted = false
            if resume { play() }
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ sender: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor [weak self] in
            guard let self, sender === self.player, let book = self.book, let track = self.track else { return }
            self.playing = false
            self.ticker?.cancel()
            guard flag else {
                self.failure = "Playback stopped before the chapter ended."
                return
            }
            let next = self.index + 1
            if next < book.tracks.count {
                self.player = nil
                self.history.save(book, index: next, seconds: 0, mirror: true)
                self.changeTrack(next)
            } else {
                self.completed = true
                self.time = track.duration
                self.history.save(book, index: self.index, seconds: 0, mirror: true, finished: true)
                self.updateNowPlaying()
                try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            }
        }
    }

    private func updateNowPlaying() {
        guard let book, let track else { return }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [
            MPMediaItemPropertyTitle: "\(title) · \(track.title)",
            MPMediaItemPropertyArtist: book.narrator,
            MPMediaItemPropertyPlaybackDuration: track.duration,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: time,
            MPNowPlayingInfoPropertyPlaybackRate: playing ? 1.0 : 0.0
        ]
    }

    private func installControls() {
        guard commands.isEmpty else { return }
        let center = MPRemoteCommandCenter.shared()
        func register(_ command: MPRemoteCommand, _ action: @escaping @MainActor (AudiobookPlayer) -> Void) {
            let token = command.addTarget { [weak self] _ in
                Task { @MainActor in if let self { action(self) } }
                return .success
            }
            commands.append((command, token))
        }
        center.skipBackwardCommand.preferredIntervals = [15]
        center.skipForwardCommand.preferredIntervals = [15]
        register(center.playCommand) { $0.play() }
        register(center.pauseCommand) { $0.pause() }
        register(center.togglePlayPauseCommand) { $0.toggle() }
        register(center.skipForwardCommand) { $0.seek($0.time + 15) }
        register(center.skipBackwardCommand) { $0.seek($0.time - 15) }
    }
}

/// The bar that stays at the foot of the app while a book is playing.
struct MiniPlayer: View {
    @ObservedObject private var player = AudiobookPlayer.shared
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if let track = player.track {
            let pal = Palette.forScheme(scheme)
            let status = player.failure != nil ? "Audio unavailable"
                : player.paragraphs.isEmpty ? "Loading"
                : "\(clockLabel(player.time)) of \(clockLabel(track.duration.rounded()))"
            HStack(spacing: 4) {
                Button { player.show() } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "headphones").foregroundStyle(pal.accent)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("\(player.title) · \(track.title)")
                                .font(.system(.subheadline, design: .serif, weight: .semibold))
                                .foregroundStyle(pal.ink).lineLimit(1)
                            Text(status).font(.caption.monospacedDigit()).foregroundStyle(pal.inkSoft)
                        }
                        Spacer(minLength: 0)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Show the paragraph being read")
                .accessibilityValue("\(track.title), \(status)")
                Button { player.seek(player.time - 15) } label: {
                    Image(systemName: "gobackward.15").font(.body).frame(width: 40, height: 44)
                }
                .accessibilityLabel("Back 15 seconds")
                Button { player.toggle() } label: {
                    Image(systemName: player.playing ? "pause.fill" : "play.fill").font(.title3)
                        .frame(width: 44, height: 44)
                }
                .accessibilityLabel(player.playing ? "Pause" : "Play")
                Button { player.close() } label: {
                    Image(systemName: "xmark").font(.subheadline.weight(.semibold))
                        .frame(width: 44, height: 44)
                }
                .accessibilityLabel("Stop listening")
            }
            .foregroundStyle(pal.ink)
            .padding(.leading, 18).padding(.trailing, 6).padding(.vertical, 5)
            .background(pal.rail)
            .overlay(alignment: .top) { Rectangle().fill(pal.rule).frame(height: 1) }
        }
    }
}
