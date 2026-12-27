import SwiftUI

@main
struct LectioApp: App {
    @StateObject private var library = Library()
    @StateObject private var saved = SavedStore()
    @StateObject private var reading = ReadingState()
    @StateObject private var theme = AppTheme()
    @ObservedObject private var audio = AudiobookPlayer.shared
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            LibraryView()
                // The audiobook belongs to the app, not a screen: it plays on under any page.
                .safeAreaInset(edge: .bottom, spacing: 0) { MiniPlayer() }
                .sheet(isPresented: $audio.presented) { ListeningView() }
                .environmentObject(library)
                .environmentObject(saved)
                .environmentObject(reading)
                .environmentObject(theme)
                .preferredColorScheme(theme.preferredColorScheme)
        }
        // Back in the foreground on a later day: books released today appear.
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { library.refreshReleases() }
        }
    }
}
