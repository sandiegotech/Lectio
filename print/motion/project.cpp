// Perspective projection of the textured engraving. Input and output use OpenCV's BGR order.
// X and Y are measured in the square 400-unit print area. A 2.5-unit mesh has 160 cells.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

namespace {
constexpr int N = 160, W = 800, T = 1200;
struct Vertex {
    float x, y, z, lit;
};
struct RGB {
    uint8_t c[3];
};
struct Ink {
    uint8_t c[4];
};
struct Screen {
    float x, y, inv, u, v, lit;
};
constexpr float gold[] = {.47f, .82f, 1.f};
inline uint8_t channel(float v) { return uint8_t(std::clamp(v + .5f, 0.f, 255.f)); }
} // namespace

extern "C" void project(const Ink *plate, const RGB *paper, const Vertex *mesh, const float *sky,
                        const float *light, RGB *frame) {
    std::vector<Screen> screen((N + 1) * (N + 1));
    std::vector<float> depth(W * W, 0.f);
    for (int i = 0; i <= N; ++i)
        for (int j = 0; j <= N; ++j) {
            int k = i * (N + 1) + j;
            auto v = mesh[k];
            float q = 1100.f / (1100.f - v.z);
            screen[k] = {399.5f + 2.f * (v.x - 200.f) * q, 399.5f + 2.f * (v.y - 200.f) * q, q,
                         j * (float(T) / N) * q,           i * (float(T) / N) * q,           v.lit * q};
        }
    auto triangle = [&](int i, int j, int k) {
        auto a = screen[i], b = screen[j], c = screen[k];
        int x0 = std::max(0, int(std::ceil(std::min({a.x, b.x, c.x}))));
        int y0 = std::max(0, int(std::ceil(std::min({a.y, b.y, c.y}))));
        int x1 = std::min(W - 1, int(std::floor(std::max({a.x, b.x, c.x}))));
        int y1 = std::min(W - 1, int(std::floor(std::max({a.y, b.y, c.y}))));
        float det = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
        if (std::abs(det) < 1.e-6f)
            return;
        float g = (c.y - a.y) / det, h = (a.x - c.x) / det, l = (a.y - b.y) / det, m = (b.x - a.x) / det;
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++) {
                float B = (x - a.x) * g + (y - a.y) * h, C = (x - a.x) * l + (y - a.y) * m,
                      A = 1 - B - C;
                if (std::min({A, B, C}) < -.0001f)
                    continue;
                int id = y * W + x;
                float q = A * a.inv + B * b.inv + C * c.inv;
                if (q <= depth[id])
                    continue;
                float u = (A * a.u + B * b.u + C * c.u) / q - .5f,
                      v = (A * a.v + B * b.v + C * c.v) / q - .5f;
                int px = int(u), py = int(v);
                if (px < 0 || py < 0 || px >= T - 1 || py >= T - 1)
                    continue;
                const Ink *p = plate + py * T + px;
                if (!(p->c[3] | p[1].c[3] | p[T].c[3] | p[T + 1].c[3]))
                    continue;
                float dx = u - px, dy = v - py;
                auto sample = [&](int f) {
                    return (p->c[f] * (1 - dx) + p[1].c[f] * dx) * (1 - dy) +
                           (p[T].c[f] * (1 - dx) + p[T + 1].c[f] * dx) * dy;
                };
                float alpha = sample(3) / 255.f;
                if (alpha < .001f)
                    continue;
                float gain = (A * a.lit + B * b.lit + C * c.lit) / q;
                depth[id] = q;
                for (int f = 0; f < 3; f++) {
                    float board = paper[id].c[f] + sky[id] * gold[f];
                    frame[id].c[f] =
                        channel(board * (1 - alpha) + sample(f) * gain + light[id] * gold[f]);
                }
            }
    };
    for (int y = 0; y < N; y++)
        for (int x = 0; x < N; x++) {
            int a = y * (N + 1) + x;
            triangle(a, a + 1, a + N + 1);
            triangle(a + 1, a + N + 2, a + N + 1);
        }
    for (int i = 0; i < W * W; i++)
        if (depth[i] == 0) {
            for (int f = 0; f < 3; f++)
                frame[i].c[f] = channel(paper[i].c[f] + (sky[i] + light[i]) * gold[f]);
        }
}
