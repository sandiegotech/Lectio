import Foundation
import UIKit

// Word-normalization used across tap-to-define, saved words, and the glossary index.
// (Generic dictionary lookups go through SystemDictionary, below — Lectio no longer
// bundles a dictionary; the curated glossary is tier 1, Apple's on-device dictionary
// is tier 2.)
enum WordDictionary {
    // Lowercase, strip surrounding punctuation/quotes — but keep internal hyphens/apostrophes.
    static func normalize(_ word: String) -> String {
        word.lowercased().trimmingCharacters(in: trimSet)
    }
    // Built once: every token of every paragraph on screen goes through normalize.
    private static let trimSet = CharacterSet.alphanumerics.inverted.subtracting(CharacterSet(charactersIn: "-'"))

    // Whole-word, case-insensitive: "Ares" matches "Ares," and "ARES" but not "spares".
    // Works for multi-word terms and any script (Character.isLetter covers Greek etc.).
    static func containsWord(_ term: String, in text: String) -> Bool {
        let needle = term.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !needle.isEmpty else { return false }
        func isWordChar(_ c: Character?) -> Bool { c.map { $0.isLetter || $0.isNumber } ?? false }
        var from = text.startIndex
        while from < text.endIndex,
              let r = text.range(of: needle, options: .caseInsensitive, range: from..<text.endIndex) {
            let before = r.lowerBound > text.startIndex ? text[text.index(before: r.lowerBound)] : nil
            let after = r.upperBound < text.endIndex ? text[r.upperBound] : nil
            if !isWordChar(before) && !isWordChar(after) { return true }
            from = text.index(after: r.lowerBound)
        }
        return false
    }
}

// Apple's on-device reference dictionary (free, offline, modern) — the tier-2 fallback
// for any word the curated glossary doesn't cover. iOS exposes no API to read the
// definition text inline, so we present the system panel rather than rendering it in
// the WordCard. `hasDefinition` lets us only offer the lookup when the OS actually
// knows the word.
enum SystemDictionary {
    static func hasDefinition(_ term: String) -> Bool {
        UIReferenceLibraryViewController.dictionaryHasDefinition(forTerm: term)
    }

    static func lookUp(_ term: String) {
        guard let presenter = topViewController() else { return }
        presenter.present(UIReferenceLibraryViewController(term: term), animated: true)
    }

    private static func topViewController() -> UIViewController? {
        let scene = UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .first { $0.activationState == .foregroundActive }
        var top = scene?.windows.first { $0.isKeyWindow }?.rootViewController
        while let presented = top?.presentedViewController { top = presented }
        return top
    }
}

// Old forms the classics are full of. The on-device model is unreliable on these small
// words, and the answer never depends on the sentence, so they are simply written down.
enum OldForms {
    static func meaning(_ word: String) -> String? { table[word] }
    private static let table: [String: String] = [
        "thou": "You, said to one person. An old form.",
        "thee": "You, said to one person. An old form.",
        "thy": "Your. An old form.",
        "thine": "Yours, or your before a vowel. An old form.",
        "thyself": "Yourself. An old form.",
        "ye": "You, said to more than one person. An old form.",
        "art": "Are, as in \u{201C}thou art.\u{201D} An old form.",
        "wast": "Were, as in \u{201C}thou wast.\u{201D} An old form.",
        "wert": "Were. An old form.",
        "hast": "Have, as in \u{201C}thou hast.\u{201D} An old form.",
        "hath": "Has. An old form.",
        "hadst": "Had. An old form.",
        "dost": "Do, as in \u{201C}thou dost.\u{201D} An old form.",
        "doth": "Does. An old form.",
        "didst": "Did. An old form.",
        "shalt": "Shall, as in \u{201C}thou shalt.\u{201D} An old form.",
        "wilt": "Will, as in \u{201C}thou wilt.\u{201D} An old form.",
        "canst": "Can. An old form.",
        "wouldst": "Would. An old form.",
        "shouldst": "Should. An old form.",
        "mayst": "May. An old form.",
        "saith": "Says. An old form.",
        "unto": "To. An old form.",
        "ere": "Before. An old word.",
        "oft": "Often. An old form.",
        "nay": "No. An old word.",
        "yea": "Yes, or indeed. An old word.",
        "aye": "Yes; or, in older verse, always.",
        "whence": "From where. An old word.",
        "whither": "To where. An old word.",
        "hither": "To this place. An old word.",
        "thither": "To that place. An old word.",
        "thence": "From there. An old word.",
        "hence": "From here; or, for this reason.",
        "wherefore": "Why, or for which reason. An old word.",
        "whereof": "Of which, or of what. An old word.",
        "betwixt": "Between. An old word.",
        "verily": "Truly. An old word.",
        "forsooth": "Indeed, in truth. An old word.",
        "methinks": "It seems to me. An old word.",
        "prithee": "Please; short for \u{201C}I pray thee.\u{201D}",
        "anon": "Soon, or at once. An old word.",
        "'tis": "It is. An old short form.",
        "'twas": "It was. An old short form.",
        "o'er": "Over. A short form used in verse.",
        "e'er": "Ever. A short form used in verse.",
        "ne'er": "Never. A short form used in verse.",
        "wroth": "Angry. An old word.",
        "quoth": "Said. An old word.",
        "spake": "Spoke. An old form.",
        "begat": "Fathered. An old form of \u{201C}begot.\u{201D}",
        "behold": "Look, or see.",
        "lo": "Look. An old word used to draw attention."
    ]
}

extension WordDictionary {
    /// A capitalized word that is not just the start of a sentence: a person, place, people
    /// or title. `tokens` are the paragraph's tokens and `index` the held one.
    static func looksLikeName(tokens: [String], index: Int) -> Bool {
        guard tokens.indices.contains(index) else { return false }
        let raw = tokens[index].trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        guard let first = raw.first, first.isUppercase, raw != "I", raw.count > 1 else { return false }
        var before = index - 1
        while before >= 0, tokens[before].trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { before -= 1 }
        let opensSentence = before < 0 || {
            let prev = tokens[before].trimmingCharacters(in: .whitespacesAndNewlines)
                .trimmingCharacters(in: CharacterSet(charactersIn: "\"\u{201D}\u{2019}')"))
            return prev.last.map { ".?!:".contains($0) } ?? true
        }()
        if !opensSentence { return true }
        // First word of a sentence: a name if the lowercase form is not an English word.
        let lower = raw.lowercased()
        let miss = UITextChecker().rangeOfMisspelledWord(in: lower, range: NSRange(location: 0, length: lower.utf16.count),
                                                         startingAt: 0, wrap: false, language: "en")
        return miss.location != NSNotFound
    }
}
