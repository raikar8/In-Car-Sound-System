// ics_dsp: native graph processor for the In-Car Sound System.
//
// Executes the same compiled graph as engine/processor.py (master filters, routing edges,
// bass redirects in bus order, per-output filters, gain, polarity, delay), with the
// arithmetic of a real automotive DSP:
//
//   mode 0  float64, direct form II transposed   (reference: equals scipy's sosfilt)
//   mode 1  float32, direct form II transposed   (ARM / SHARC float, the common naive choice)
//   mode 2  float32, direct form I               (same chips, the structure DSP vendors recommend)
//   mode 3  fixed Q8.24, direct form I, 64-bit accumulator, saturating 32-bit data
//                                                 (SigmaDSP ADAU145x-style word format)
//   mode 4  fixed Q5.23, 28-bit data              (older SigmaDSP ADAU170x-style word format)
//   mode 5  fixed Q8.24 + second-order error feedback (rounding error shaped by (1 - z^-1)^2)
//   mode 6  fixed Q5.23 + second-order error feedback
//
// The graph arrives as a flat "program" of doubles built by engine/native.py (layout below),
// so no JSON parser is needed here. C ABI for ctypes; no allocation on the audio path.
//
// Program layout (all values are doubles):
//   version(=2) fs n_in n_bus n_out max_block
//   master: n_sec, n_sec*5 coefficients (b0 b1 b2 a1 a2), applied to every input channel
//   n_edges, then per edge: in_ch dst_bus gain n_sec coeffs...
//   n_groups (redirects, in bus order), then per group: src_bus n_sec coeffs... n_targets (dst_bus gain)...
//   per output (n_out of them): src_bus(-1 = none) gain delay_samples n_sec coeffs... n_fir taps...
//   (the FIR runs after the gain, before the delay: linear-phase crossovers, see linphase.py;
//    its taps are stored in the data format, products summed in the wide accumulator)

#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>
#include <algorithm>

#if defined(_WIN32)
#define ICS_API extern "C" __declspec(dllexport)
#else
#define ICS_API extern "C" __attribute__((visibility("default")))
#endif

namespace {

struct Coef { double b0, b1, b2, a1, a2; };

// ---- arithmetic policies ---------------------------------------------------------------------

struct F64 {
    using S = double;                          // sample / state type
    static S from(double x) { return x; }
    static double to(S x) { return x; }
    static S mul(S a, S g) { return a * g; }
    static S add(S a, S b) { return a + b; }
};

struct F32 {
    using S = float;
    static S from(double x) { return static_cast<float>(x); }
    static double to(S x) { return x; }
    static S mul(S a, S g) { return a * g; }
    static S add(S a, S b) { return a + b; }
};

template <int FRAC, int BITS>
struct Fixed {
    using S = int32_t;
    static constexpr int64_t MAXV = (int64_t(1) << (BITS - 1)) - 1;
    static constexpr int64_t MINV = -(int64_t(1) << (BITS - 1));
    static S sat(int64_t v) { return static_cast<S>(std::min(std::max(v, MINV), MAXV)); }
    static S from(double x) {
        double v = std::nearbyint(x * double(int64_t(1) << FRAC));
        if (v > double(MAXV)) return static_cast<S>(MAXV);
        if (v < double(MINV)) return static_cast<S>(MINV);
        return static_cast<S>(v);
    }
    static double to(S x) { return double(x) / double(int64_t(1) << FRAC); }
    static int64_t coef(double c) { return static_cast<int64_t>(std::nearbyint(c * double(int64_t(1) << FRAC))); }
    // product of a sample and a fixed coefficient, rounded back to the data format
    static S mulq(S a, int64_t gq) {
        int64_t p = int64_t(a) * gq;
        return sat((p + (int64_t(1) << (FRAC - 1))) >> FRAC);
    }
    static S add(S a, S b) { return sat(int64_t(a) + int64_t(b)); }
};

// ---- biquad cascades -------------------------------------------------------------------------

struct CascadeBase {
    virtual ~CascadeBase() = default;
    virtual void run(double* x, int n) = 0;   // in place on a double buffer (format-quantized inside)
};

// Floating point, direct form II transposed (as scipy.signal.sosfilt)
template <class T>
struct CascadeDF2T : CascadeBase {
    std::vector<Coef> c;
    std::vector<T> z;                           // 2 per section
    explicit CascadeDF2T(const std::vector<Coef>& cc) : c(cc), z(cc.size() * 2, T(0)) {}
    void run(double* x, int n) override {
        const size_t ns = c.size();
        for (int i = 0; i < n; ++i) {
            T v = static_cast<T>(x[i]);
            for (size_t s = 0; s < ns; ++s) {
                const T b0 = T(c[s].b0), b1 = T(c[s].b1), b2 = T(c[s].b2), a1 = T(c[s].a1), a2 = T(c[s].a2);
                T* zz = &z[2 * s];
                T y = b0 * v + zz[0];
                zz[0] = b1 * v - a1 * y + zz[1];
                zz[1] = b2 * v - a2 * y;
                v = y;
            }
            x[i] = double(v);
        }
    }
};

// Floating point, direct form I (states are past inputs and outputs: no internal gain peaks)
template <class T>
struct CascadeDF1 : CascadeBase {
    std::vector<Coef> c;
    std::vector<T> s;                           // x1 x2 y1 y2 per section
    explicit CascadeDF1(const std::vector<Coef>& cc) : c(cc), s(cc.size() * 4, T(0)) {}
    void run(double* x, int n) override {
        const size_t ns = c.size();
        for (int i = 0; i < n; ++i) {
            T v = static_cast<T>(x[i]);
            for (size_t k = 0; k < ns; ++k) {
                T* st = &s[4 * k];
                const T y = T(c[k].b0) * v + T(c[k].b1) * st[0] + T(c[k].b2) * st[1] - T(c[k].a1) * st[2] - T(c[k].a2) * st[3];
                st[1] = st[0]; st[0] = v; st[3] = st[2]; st[2] = y;
                v = y;
            }
            x[i] = double(v);
        }
    }
};

// Fixed point, direct form I, products summed in a 64-bit accumulator, one rounding per output.
// With EF, the bits dropped by that rounding are fed back (2 e[n-1] - e[n-2]), so the rounding
// noise reaches the output through (1 - z^-1)^2 / A(z) instead of 1 / A(z): the zeros at DC
// cancel the huge low-frequency gain of poles close to z = 1 (error spectrum shaping).
template <int FRAC, int BITS, bool EF = false>
struct CascadeFixed : CascadeBase {
    using A = Fixed<FRAC, BITS>;
    struct Q { int64_t b0, b1, b2, a1, a2; };
    std::vector<Q> c;
    std::vector<int32_t> s;
    std::vector<int64_t> e;                     // e1 e2 per section (accumulator units)
    explicit CascadeFixed(const std::vector<Coef>& cc) : s(cc.size() * 4, 0), e(cc.size() * 2, 0) {
        for (auto& k : cc) c.push_back({A::coef(k.b0), A::coef(k.b1), A::coef(k.b2), A::coef(k.a1), A::coef(k.a2)});
    }
    void run(double* x, int n) override {
        const size_t ns = c.size();
        for (int i = 0; i < n; ++i) {
            int32_t v = A::from(x[i]);
            for (size_t k = 0; k < ns; ++k) {
                int32_t* st = &s[4 * k];
                int64_t acc = c[k].b0 * v + c[k].b1 * st[0] + c[k].b2 * st[1] - c[k].a1 * st[2] - c[k].a2 * st[3];
                if (EF) acc += 2 * e[2 * k] - e[2 * k + 1];
                const int32_t y = A::sat((acc + (int64_t(1) << (FRAC - 1))) >> FRAC);
                if (EF) { e[2 * k + 1] = e[2 * k]; e[2 * k] = acc - int64_t(y) * (int64_t(1) << FRAC); }
                st[1] = st[0]; st[0] = v; st[3] = st[2]; st[2] = y;
                v = y;
            }
            x[i] = A::to(v);
        }
    }
};

CascadeBase* make_cascade(int mode, const std::vector<Coef>& c) {
    switch (mode) {
        case 0: return new CascadeDF2T<double>(c);
        case 1: return new CascadeDF2T<float>(c);
        case 2: return new CascadeDF1<float>(c);
        case 3: return new CascadeFixed<24, 32>(c);
        case 4: return new CascadeFixed<23, 28>(c);
        case 5: return new CascadeFixed<24, 32, true>(c);
        case 6: return new CascadeFixed<23, 28, true>(c);
        default: return nullptr;
    }
}

// Quantize a value to the processor's data format (what a bus or delay line stores).
double quant(int mode, double v) {
    switch (mode) {
        case 1: case 2: return double(float(v));
        case 3: case 5: return Fixed<24, 32>::to(Fixed<24, 32>::from(v));
        case 4: case 6: return Fixed<23, 28>::to(Fixed<23, 28>::from(v));
        default: return v;
    }
}
double qmul(int mode, double v, double g) {
    switch (mode) {
        case 1: case 2: return double(float(v) * float(g));
        case 3: case 5: { using A = Fixed<24, 32>; return A::to(A::mulq(A::from(v), A::coef(g))); }
        case 4: case 6: { using A = Fixed<23, 28>; return A::to(A::mulq(A::from(v), A::coef(g))); }
        default: return v * g;
    }
}

struct Edge { int ch, dst; double gain; CascadeBase* f; };
struct Target { int dst; double gain; };
struct Group { int src; CascadeBase* f; std::vector<Target> targets; };
struct Output {
    int src; double gain; int delay; CascadeBase* f; std::vector<double> line; int pos;
    std::vector<double> fir, hist; int hpos = 0;   // FIR taps and a circular history of the same length
};

// Direct-form FIR: one wide accumulator per sample (float64 for float modes, as a 64-bit
// fixed-point MAC would be), rounded once to the data format.
void run_fir(int mode, Output& o, double* s, int n) {
    const int L = int(o.fir.size());
    for (int i = 0; i < n; ++i) {
        o.hist[o.hpos] = s[i];
        double acc = 0.0; int r = o.hpos;
        for (int k = 0; k < L; ++k) { acc += o.fir[k] * o.hist[r]; if (--r < 0) r = L - 1; }
        o.hpos = (o.hpos + 1) % L;
        s[i] = (mode == 1 || mode == 2) ? double(float(acc)) : quant(mode, acc);
    }
}

struct Processor {
    int mode = 0, fs = 0, n_in = 0, n_bus = 0, n_out = 0, max_block = 0;
    std::vector<CascadeBase*> master;           // one per input channel
    std::vector<Edge> edges;
    std::vector<Group> groups;
    std::vector<Output> outputs;
    std::vector<double> bus, scratch, inbuf;
    std::vector<char> bus_used;
    ~Processor() {
        for (auto* m : master) delete m;
        for (auto& e : edges) delete e.f;
        for (auto& g : groups) delete g.f;
        for (auto& o : outputs) delete o.f;
    }
};

struct Reader {
    const double* p; int len; int i = 0; bool ok = true;
    double next() { if (i >= len) { ok = false; return 0.0; } return p[i++]; }
    std::vector<Coef> coefs() {
        int n = int(next());
        std::vector<Coef> c;
        for (int k = 0; k < n && ok; ++k) { Coef q; q.b0 = next(); q.b1 = next(); q.b2 = next(); q.a1 = next(); q.a2 = next(); c.push_back(q); }
        return c;
    }
};

}  // namespace

ICS_API void* ics_create(const double* prog, int len, int mode) {
    if (mode < 0 || mode > 6) return nullptr;
    Reader r{prog, len};
    if (int(r.next()) != 2) return nullptr;
    auto* P = new Processor();
    P->mode = mode;
    P->fs = int(r.next()); P->n_in = int(r.next()); P->n_bus = int(r.next());
    P->n_out = int(r.next()); P->max_block = int(r.next());
    auto mc = r.coefs();
    for (int ch = 0; ch < P->n_in; ++ch) P->master.push_back(mc.empty() ? nullptr : make_cascade(mode, mc));
    int ne = int(r.next());
    for (int k = 0; k < ne && r.ok; ++k) {
        Edge e; e.ch = int(r.next()); e.dst = int(r.next()); e.gain = r.next();
        auto c = r.coefs(); e.f = c.empty() ? nullptr : make_cascade(mode, c);
        P->edges.push_back(e);
    }
    int ng = int(r.next());
    for (int k = 0; k < ng && r.ok; ++k) {
        Group g; g.src = int(r.next());
        auto c = r.coefs(); g.f = c.empty() ? nullptr : make_cascade(mode, c);
        int nt = int(r.next());
        for (int t = 0; t < nt && r.ok; ++t) { Target tg; tg.dst = int(r.next()); tg.gain = r.next(); g.targets.push_back(tg); }
        P->groups.push_back(g);
    }
    for (int k = 0; k < P->n_out && r.ok; ++k) {
        Output o; o.src = int(r.next()); o.gain = r.next(); o.delay = int(r.next());
        auto c = r.coefs(); o.f = c.empty() ? nullptr : make_cascade(mode, c);
        o.line.assign(size_t(std::max(o.delay, 0)) + 1, 0.0); o.pos = 0;
        int nf = int(r.next());
        for (int t = 0; t < nf && r.ok; ++t) o.fir.push_back(quant(mode, r.next()));
        o.hist.assign(o.fir.size(), 0.0);
        P->outputs.push_back(std::move(o));
    }
    if (!r.ok || P->max_block <= 0) { delete P; return nullptr; }
    P->bus.assign(size_t(P->n_bus) * P->max_block, 0.0);
    P->bus_used.assign(P->n_bus, 0);
    P->scratch.assign(P->max_block, 0.0);
    P->inbuf.assign(size_t(P->n_in) * P->max_block, 0.0);
    return P;
}

// in: n_in rows of n samples (row-major), out: n_out rows of n samples. n <= max_block.
ICS_API int ics_process(void* h, const double* in, double* out, int n) {
    auto* P = static_cast<Processor*>(h);
    if (!P || n < 0 || n > P->max_block) return -1;
    const int mode = P->mode;
    const int mb = P->max_block;
    for (int ch = 0; ch < P->n_in; ++ch) {
        double* x = &P->inbuf[size_t(ch) * mb];
        for (int i = 0; i < n; ++i) x[i] = quant(mode, in[size_t(ch) * n + i]);
        if (P->master[ch]) P->master[ch]->run(x, n);
    }
    std::fill(P->bus_used.begin(), P->bus_used.end(), 0);
    double* s = P->scratch.data();
    for (auto& e : P->edges) {
        std::memcpy(s, &P->inbuf[size_t(e.ch) * mb], sizeof(double) * n);
        if (e.f) e.f->run(s, n);
        double* b = &P->bus[size_t(e.dst) * mb];
        if (!P->bus_used[e.dst]) { for (int i = 0; i < n; ++i) b[i] = qmul(mode, s[i], e.gain); P->bus_used[e.dst] = 1; }
        else for (int i = 0; i < n; ++i) b[i] = quant(mode, b[i] + qmul(mode, s[i], e.gain));
    }
    for (auto& g : P->groups) {
        if (!P->bus_used[g.src]) {             // keep filter state consistent with the reference
            std::fill(s, s + n, 0.0);
            if (g.f) g.f->run(s, n);
            continue;
        }
        std::memcpy(s, &P->bus[size_t(g.src) * mb], sizeof(double) * n);
        if (g.f) g.f->run(s, n);
        for (auto& t : g.targets) {
            double* b = &P->bus[size_t(t.dst) * mb];
            if (!P->bus_used[t.dst]) { for (int i = 0; i < n; ++i) b[i] = qmul(mode, s[i], t.gain); P->bus_used[t.dst] = 1; }
            else for (int i = 0; i < n; ++i) b[i] = quant(mode, b[i] + qmul(mode, s[i], t.gain));
        }
    }
    for (int k = 0; k < P->n_out; ++k) {
        auto& o = P->outputs[k];
        double* y = out + size_t(k) * n;
        if (o.src >= 0 && P->bus_used[o.src]) {
            std::memcpy(s, &P->bus[size_t(o.src) * mb], sizeof(double) * n);
            if (o.f) o.f->run(s, n);
            for (int i = 0; i < n; ++i) s[i] = qmul(mode, s[i], o.gain);
        } else {
            std::fill(s, s + n, 0.0);
        }
        if (!o.fir.empty()) run_fir(mode, o, s, n);
        const int L = int(o.line.size());       // circular delay line of delay+1 samples
        for (int i = 0; i < n; ++i) {
            o.line[o.pos] = s[i];
            int rd = o.pos - o.delay; if (rd < 0) rd += L;
            y[i] = o.line[rd];
            o.pos = (o.pos + 1) % L;
        }
    }
    return 0;
}

ICS_API void ics_destroy(void* h) { delete static_cast<Processor*>(h); }

ICS_API int ics_version() { return 2; }
