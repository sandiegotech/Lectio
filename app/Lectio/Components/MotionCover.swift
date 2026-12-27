import AVFoundation
import SwiftUI

// Used on the book page and in its zoomable preview only. The still cover sets
// the layout and stays underneath until the first video frame is ready.
struct MotionCover: View {
    let workID: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var visible = false
    @State private var clip: URL?

    var body: some View {
        Color.clear
            .overlay {
                if visible, !reduceMotion {
                    if let clip {
                        // The moving plate occupies y = 490…1290 on the 1700-unit
                        // master. Keep the type and imprint at still-image resolution.
                        CoverLoop(url: clip, playing: scenePhase == .active)
                            .id(clip)
                            .mask(LinearGradient(stops: [
                                .init(color: .clear, location: 0.27),
                                .init(color: .black, location: 0.29),
                                .init(color: .black, location: 0.76),
                                .init(color: .clear, location: 0.78)
                            ], startPoint: .top, endPoint: .bottom))
                    }
                    Color.clear.task(id: workID) {
                        clip = nil
                        let earliest = ContinuousClock.now + .milliseconds(450)
                        guard let url = await MotionCoverCache.shared.file(for: workID) else { return }
                        try? await Task.sleep(until: earliest, clock: .continuous)
                        if !Task.isCancelled { clip = url }
                    }
                }
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)
            .onAppear { visible = true }
            .onDisappear { visible = false; clip = nil }
    }
}

private struct CoverLoop: UIViewRepresentable {
    let url: URL
    let playing: Bool

    final class Surface: UIView {
        override class var layerClass: AnyClass { AVPlayerLayer.self }
        let queue = AVQueuePlayer()
        var looper: AVPlayerLooper?
        var observation: NSKeyValueObservation?
    }

    func makeUIView(context: Context) -> Surface {
        let view = Surface()
        view.isOpaque = false
        view.queue.isMuted = true
        view.queue.allowsExternalPlayback = false
        view.looper = AVPlayerLooper(player: view.queue, templateItem: AVPlayerItem(url: url))
        let layer = view.layer as! AVPlayerLayer
        layer.videoGravity = .resizeAspectFill
        view.alpha = 0
        layer.player = view.queue
        view.observation = layer.observe(\.isReadyForDisplay, options: [.initial, .new]) { layer, _ in
            guard layer.isReadyForDisplay else { return }
            DispatchQueue.main.async { [weak layer] in
                guard let surface = layer?.delegate as? Surface else { return }
                UIView.animate(withDuration: 0.45) { surface.alpha = 1 }
            }
        }
        return view
    }

    func updateUIView(_ view: Surface, context: Context) {
        if playing { view.queue.play() } else { view.queue.pause() }
    }

    static func dismantleUIView(_ view: Surface, coordinator: ()) {
        view.observation = nil
        view.queue.pause()
        view.looper?.disableLooping()
        (view.layer as? AVPlayerLayer)?.player = nil
        view.queue.removeAllItems()
    }
}
