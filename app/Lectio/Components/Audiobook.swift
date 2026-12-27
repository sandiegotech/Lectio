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
        Button { AudiobookPlayer.shared.open(book, index: index, library: library, reading: reading) } label: {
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
                AudiobookPlayer.shared.open(book, index: index, library: library, reading: reading)
            }
        }
        #endif
    }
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
    @Published var presented = false
    var scrubbing = false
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

    /// Show the player. A chapter that is already loaded keeps playing where it is.
    func open(_ book: Audiobook, index: Int, library: Library, reading: ReadingState) {
        self.library = library
        self.reading = reading
        presented = true
        if self.book?.editionId == book.editionId, self.index == index, player != nil { return }
        stop()
        self.book = book
        self.index = index
        title = library.work(id: book.workId)?.title ?? book.narrator
        load()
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
            time = saved?.section == sectionID && saved?.finished == false ? saved?.seconds ?? 0 : 0
            audio.currentTime = time
            paragraphs = lines
            installControls()
            play()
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
            updateNowPlaying()
        } catch { failure = "Playback could not start." }
    }

    func pause() {
        guard let audio = player else { return }
        audio.pause()
        playing = false
        ticker?.cancel()
        save()
        updateNowPlaying()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    func toggle() { playing ? pause() : play() }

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
        presented = false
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
    }

    private func startTicker() {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(250))
                guard let self, self.playing, !Task.isCancelled else { return }
                if !self.scrubbing { self.tick() }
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
        if let track = player.track, !player.presented {
            let pal = Palette.forScheme(scheme)
            let status = player.failure != nil ? "Audio unavailable"
                : player.paragraphs.isEmpty ? "Loading"
                : "\(clockLabel(player.time)) of \(clockLabel(track.duration.rounded()))"
            HStack(spacing: 4) {
                Button { player.presented = true } label: {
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
                .accessibilityLabel("Open audiobook player")
                .accessibilityValue("\(track.title), \(status)")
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

struct ListeningView: View {
    @ObservedObject private var session = AudiobookPlayer.shared
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dismiss) private var dismiss
    private var pal: Palette { .forScheme(scheme) }
    private var time: Double { session.time }
    private var active: Int { session.active }
    private var paragraphs: [String] { session.paragraphs }

    var body: some View {
        if let book = session.book, let track = session.track {
            content(book, track)
        }
    }

    private func content(_ book: Audiobook, _ track: Audiobook.Track) -> some View {
        VStack(spacing: 16) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    if book.tracks.count > 1 {
                        Menu {
                            ForEach(book.tracks.indices, id: \.self) { n in
                                Button { session.changeTrack(n) } label: {
                                    if n == session.index { Label(track.title, systemImage: "checkmark") }
                                    else { Text(book.tracks[n].title) }
                                }
                            }
                        } label: {
                            Label("\(track.title) · \(session.index + 1) of \(book.tracks.count)", systemImage: "list.bullet").font(.headline)
                        }
                    } else {
                        Text(track.title).font(.system(.title2, design: .serif))
                    }
                    Text(book.narrator).font(.caption).foregroundStyle(pal.inkSoft)
                    Link("How we re-created the voice with AI", destination: book.notesURL)
                        .font(.caption)
                }
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "chevron.down.circle.fill").font(.title2)
                        .frame(width: 44, height: 44)
                }.accessibilityLabel("Hide player")
            }
            if let failure = session.failure {
                ContentUnavailableView {
                    Label("Audio unavailable", systemImage: "headphones")
                } description: {
                    Text(failure)
                } actions: {
                    Button("Try again") { session.reload() }
                }
            } else if paragraphs.isEmpty {
                Spacer()
                ProgressView("Loading " + track.title + " · " + ByteCountFormatter.string(fromByteCount: Int64(track.bytes), countStyle: .file))
                Spacer()
            } else {
                transcript(track)
                VStack(spacing: 2) {
                    Slider(value: Binding(get: { time }, set: { session.seek($0, commit: false) }),
                           in: 0...track.duration, onEditingChanged: { editing in
                        session.scrubbing = editing
                        if !editing { session.seek(time) }
                    })
                        .accessibilityLabel("Playback position").accessibilityValue(clockLabel(time))
                    HStack {
                        Text(clockLabel(time))
                        Spacer()
                        Text(clockLabel(track.duration.rounded()))
                    }.font(.caption.monospacedDigit()).foregroundStyle(pal.inkSoft)
                    HStack(spacing: 36) {
                        Button { session.seek(time - 15) } label: { Image(systemName: "gobackward.15") }
                            .accessibilityLabel("Back 15 seconds")
                        Button { session.toggle() } label: {
                            Image(systemName: session.playing ? "pause.circle.fill" : "play.circle.fill")
                                .font(.system(size: 56))
                        }.accessibilityLabel(session.playing ? "Pause" : "Play")
                        Button { session.seek(time + 15) } label: { Image(systemName: "goforward.15") }
                            .accessibilityLabel("Forward 15 seconds")
                    }.font(.title2).buttonStyle(.borderless)
                }
            }
        }
        .padding(22).background(pal.paper).foregroundStyle(pal.ink).tint(pal.accent)
    }

    private func transcript(_ track: Audiobook.Track) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    ForEach(paragraphs.indices, id: \.self) { i in
                        Button {
                            session.seek(track.marks[i].t)
                            if !session.playing { session.play() }
                        } label: {
                            Text(paragraphs[i].replacingOccurrences(of: "_", with: "")).font(.system(.body, design: .serif))
                                .lineSpacing(6).multilineTextAlignment(.leading)
                                .foregroundStyle(i == active ? pal.ink : pal.inkSoft)
                                .padding(.leading, 14)
                                .overlay(alignment: .leading) {
                                    if i == active { Rectangle().fill(pal.accent).frame(width: 2) }
                                }
                        }
                        .buttonStyle(.plain).id(i)
                        .accessibilityHint("Play from this paragraph")
                    }
                }
            }
            .id(track.sha256)
            .onAppear { proxy.scrollTo(active, anchor: .top) }
            .onChange(of: active) { _, index in
                withAnimation { proxy.scrollTo(index, anchor: .top) }
            }
        }
    }
}
