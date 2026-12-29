#pragma once
// The mutation walk of a wiring-only BPP-9000 network (qubic/core v1.319.0 on),
// 256 candidate networks at a time. Same result as the reference's
// computeScoreFromParentShift(), about ten times faster.
//
// Why: v1.319.0 raised a walk from 1,000 to 50,000 mutations. The reference scores
// them one after another (260 s per walk on the machine where this version takes
// 13-33 s), too slow to follow several lineages through an epoch.
//
// How: every neuron computes (a + b) % 3, so a trit is two bits and 256 networks
// fit into two 256-bit words per neuron. Lanes = the next 256 steps, each tried on
// the current network as if all earlier ones were rejected. The first accepted lane
// in step order ends the batch, and the walk goes on from there -- so the order of
// decisions is the reference's. A step that only rewires neurons the output never
// reads leaves the rating unchanged and is accepted without simulating it.
//
// Plain C++ with clang/GCC vector types: the same source builds for AVX2 and for
// plain x86-64. check_fastwalk.cpp compares it with the reference walk.
#include <array>
#include <cstring>
#include <vector>

template <class Miner, class Params>
struct FastWalk
{
    using Rating = score_engine::Rating;
    using u64 = unsigned long long;
    typedef u64 V __attribute__((vector_size(32)));
    static constexpr unsigned N = (unsigned)Params::populationThreshold;
    static constexpr unsigned LINKS = N * 2;
    static constexpr unsigned LANES = 256, WORDS = LANES / 64;
    static_assert(Params::numberOfNeighbors == 2, "two sources per neuron");

    // Trit planes of every neuron: v1 = "is 1", v2 = "is 2 (UNKNOWN)".
    union Row { V v; u64 w[WORDS]; };
    // One lane reads another source than the base network.
    struct Fix { unsigned short src; unsigned short word; u64 bit; };

    Row v1[N], v2[N], keep[N][2];
    std::vector<Fix> fix[N][2];
    unsigned base[LINKS], wiring[LINKS];
    std::vector<std::array<unsigned, LINKS>> lane = std::vector<std::array<unsigned, LINKS>>(LANES);
    u64 laneStep[LANES];
    std::vector<u64> targetBits;

    // Neurons whose value can reach the output.
    static void cone(const unsigned* w, unsigned char* live)
    {
        unsigned stack[N], sp = 0;
        memset(live, 0, N);
        stack[sp++] = (unsigned)Miner::outputNeuron;
        live[Miner::outputNeuron] = 1;
        while (sp)
        {
            const unsigned n = stack[--sp];
            for (unsigned k = 0; k < 2; ++k)
            {
                const unsigned s = w[n * 2 + k];
                if (!live[s]) { live[s] = 1; stack[sp++] = s; }
            }
        }
    }

    static void transpose64(u64 a[64])
    {
        u64 m = 0x00000000FFFFFFFFULL;
        for (int j = 32; j != 0; j >>= 1, m ^= (m << j))
            for (int k = 0; k < 64; k = ((k | j) + 1) & ~j)
            {
                const u64 t = ((a[k] >> j) ^ a[k | j]) & m;
                a[k] ^= t << j;
                a[k | j] ^= t;
            }
    }

    // The bits of x under mask m, packed to the low end (PEXT without BMI2).
    static u64 compress(u64 x, u64 m)
    {
        x &= m;
        u64 mk = ~m << 1;
        for (unsigned i = 0; i < 6; ++i)
        {
            u64 mp = mk ^ (mk << 1);
            mp ^= mp << 2; mp ^= mp << 4; mp ^= mp << 8; mp ^= mp << 16; mp ^= mp << 32;
            const u64 mv = mp & m;
            m = (m ^ mv) | (mv >> (1u << i));
            const u64 t = x & mv;
            x = (x ^ t) | (t >> (1u << i));
            mk &= ~mp;
        }
        return x;
    }

    static u64 low(unsigned n) { return n >= 64 ? ~0ULL : (1ULL << n) - 1; }

    u64 targetsFrom(u64 c) const
    {
        const u64 i = c >> 6, o = c & 63;
        return o ? (targetBits[i] >> o) | (targetBits[i + 1] << (64 - o)) : targetBits[i];
    }

    // Rates lanes [0, n) on the frame at m.shift: the first one with at most `bound`
    // errors, or -1. A lane that times out is never accepted.
    int firstWithin(Miner& m, unsigned n, unsigned bound)
    {
        for (unsigned i = 0; i < N; ++i)
            for (unsigned k = 0; k < 2; ++k) { fix[i][k].clear(); memset(&keep[i][k], 0xFF, sizeof(Row)); }
        unsigned char used[N] = {}, live[N];
        for (unsigned l = 0; l < n; ++l)
        {
            cone(lane[l].data(), live);
            for (unsigned i = 0; i < N; ++i)
            {
                if (!live[i]) continue;
                used[i] = 1;
                for (unsigned k = 0; k < 2; ++k)
                {
                    const unsigned s = lane[l][i * 2 + k];
                    if (s == base[i * 2 + k]) continue;
                    fix[i][k].push_back({(unsigned short)s, (unsigned short)(l >> 6), 1ULL << (l & 63)});
                    keep[i][k].w[l >> 6] &= ~(1ULL << (l & 63));
                }
            }
        }
        unsigned order[N], rows = 0;
        for (unsigned i = 0; i < N; ++i) if (used[i]) order[rows++] = i;
        for (unsigned i = 0; i < N; ++i) { memset(&v1[i], 0, sizeof(Row)); memset(&v2[i], 0xFF, sizeof(Row)); }

        const u64 first = m.shift, want = m.shift + Params::windowWidth;
        u64 count[LANES] = {};
        unsigned errors[LANES] = {};
        enum : unsigned char { OPEN, NO, YES };
        unsigned char state[LANES] = {};
        u64 emit[WORDS][64], value[WORDS][64];
        for (u64 ticks = 0;;)
        {
            for (unsigned t = 0; t < 64; ++t)
            {
                for (unsigned q = 0; q < rows; ++q)
                {
                    const unsigned i = order[q];
                    V one[2], two[2];
                    for (unsigned k = 0; k < 2; ++k)
                    {
                        const unsigned s = base[i * 2 + k];
                        one[k] = v1[s].v; two[k] = v2[s].v;
                        if (fix[i][k].empty()) continue;
                        Row a = {}, b = {};
                        for (const Fix& f : fix[i][k])
                        {
                            a.w[f.word] |= v1[f.src].w[f.word] & f.bit;
                            b.w[f.word] |= v2[f.src].w[f.word] & f.bit;
                        }
                        one[k] = (one[k] & keep[i][k].v) | a.v;
                        two[k] = (two[k] & keep[i][k].v) | b.v;
                    }
                    const V z = (one[0] | two[1]) ^ (two[0] | one[1]);      // (a + b) % 3 on the planes
                    v1[i].v = (two[0] | two[1]) ^ z;
                    v2[i].v = (one[0] | one[1]) ^ z;
                }
                for (unsigned g = 0; g < WORDS; ++g)
                {
                    emit[g][t] = ~v2[Miner::outputNeuron].w[g];
                    value[g][t] = v1[Miner::outputNeuron].w[g];
                }
            }
            for (unsigned g = 0; g < WORDS; ++g) { transpose64(emit[g]); transpose64(value[g]); }

            // The reference gives up in tick maxNumberOfTicks, before computing it.
            const u64 left = Params::maxNumberOfTicks - 1 - ticks;
            const u64 inTime = low(left >= 64 ? 64 : (unsigned)left);
            unsigned open = 0;
            int hit = -1;
            bool earlierOpen = false;
            for (unsigned l = 0; l < n; ++l)
            {
                if (state[l] == OPEN)
                {
                    const u64 e = emit[l >> 6][l & 63] & inTime;
                    unsigned got = (unsigned)__builtin_popcountll(e);
                    u64 wrong = compress(value[l >> 6][l & 63], e) ^ targetsFrom(count[l]);
                    if (got > want - count[l]) got = (unsigned)(want - count[l]);
                    wrong &= low(got);
                    if (count[l] < first)                                    // before the frame: not graded
                        wrong &= first - count[l] >= 64 ? 0ULL : ~low((unsigned)(first - count[l]));
                    errors[l] += (unsigned)__builtin_popcountll(wrong);
                    count[l] += got;
                    if (errors[l] > bound) state[l] = NO;
                    else if (count[l] == want) state[l] = YES;
                }
                if (hit < 0)
                {
                    if (state[l] == YES) hit = (int)l;
                    else if (state[l] == OPEN) { earlierOpen = true; ++open; }
                }
            }
            ticks += 64;
            if (!earlierOpen || ticks + 1 >= Params::maxNumberOfTicks) return hit;
            // A few slow lanes left (often ones that will time out): one by one.
            if (open <= 6 && ticks > 16384)
            {
                for (unsigned l = 0; l < n; ++l)
                {
                    if (state[l] == YES) return (int)l;
                    if (state[l] == NO) continue;
                    for (unsigned i = 0; i < LINKS; ++i) m.neighborIndices[i] = lane[l][i];
                    if (m.score() <= bound) return (int)l;
                }
                return -1;
            }
        }
    }

    void mutate(Miner& m, u64 step, unsigned L)
    {
        for (unsigned i = 0; i < L; ++i) m.mutateWiring(m.mutationSeed[step * Miner::MAX_CHANGES_PER_STEP + i]);
    }

    // As Miner::computeScoreFromParentShift: from the parent in m.neighborIndices,
    // leaves the committed network in m.best*.
    Rating walk(Miner& m, u64 parentShift, u64 limit, unsigned L, u64 K)
    {
        if (limit > Params::shiftCap || parentShift > limit) return Rating::worst();
        targetBits.assign(Params::sequenceLength / 64 + 3, 0);
        for (u64 i = 0; i < Params::sequenceLength; ++i)
            if (m.targetOutputs[i] == 1) targetBits[i >> 6] |= 1ULL << (i & 63);
        m.shiftLimit = limit;
        m.shift = parentShift;
        Rating cur = m.advanceShift(), best = cur;
        m.parentRating = cur;
        m.snapshotBest();
        const u64 steps = Params::numberOfMutations;
        u64 s = 0;
        while (s < steps)
        {
            if (s < K || !cur.isValid())                                      // explore, or no valid network yet:
            {                                                                 // the reference's own step
                m.snapshotPrev();
                const u64 before = m.shift;
                mutate(m, s, L);
                const Rating r = m.advanceShift();
                if (r.isValid() && (s < K ? r.errorWorseOrEqual(cur) : r.isNotWorseThan(cur))) cur = r;
                else { m.rollbackPrev(); m.shift = before; }
                if (s >= K && cur.isValid() && cur.isNotWorseThan(best)) { best = cur; m.snapshotBest(); }
                ++s;
                continue;
            }
            memcpy(base, m.neighborIndices, sizeof(base));
            memcpy(wiring, base, sizeof(wiring));
            unsigned char live[N];
            cone(base, live);
            unsigned n = 0;
            u64 q = s;
            for (; q < steps && n < LANES; ++q)
            {
                memcpy(m.neighborIndices, wiring, sizeof(wiring));
                mutate(m, q, L);
                bool same = true;
                for (unsigned k = 0; k < LINKS && same; ++k)
                    if (live[k >> 1] && m.neighborIndices[k] != wiring[k]) same = false;
                if (same) memcpy(wiring, m.neighborIndices, sizeof(wiring));   // never reaches the output: accepted
                else { memcpy(lane[n].data(), m.neighborIndices, sizeof(wiring)); laneStep[n++] = q; }
            }
            // Not worse than cur: no more errors in the same frame -- or a frame good
            // enough to slide on, where there is room to slide.
            unsigned bound = cur.error;
            if (m.shift < limit && bound < Miner::advanceThreshold) bound = (unsigned)Miner::advanceThreshold;
            const int hit = n ? firstWithin(m, n, bound) : -1;
            if (hit < 0)
            {
                memcpy(m.neighborIndices, wiring, sizeof(wiring));
                s = q;
            }
            else
            {
                memcpy(m.neighborIndices, lane[hit].data(), sizeof(wiring));
                cur = m.advanceShift();
                s = laneStep[hit] + 1;
            }
            if (cur.isNotWorseThan(best)) { best = cur; m.snapshotBest(); }
        }
        m.shift = best.shift;
        return best;
    }
};
