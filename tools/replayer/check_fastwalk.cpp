// fastwalk.h against the reference walk, on short walks that reach every branch:
// explore and exploit, each number of changes per step, a frame that slides, a
// frame already at its limit, networks that time out (forced by a short clock). Exits 1 on the first
// difference in error, shift or committed wiring. Run by build.sh with CHECK=1.
#include "bpp9000_settings_shim.h"
#include "score_bpp9000_reference.h"
#include "fastwalk.h"

#include <cstdio>
#include <memory>
#include <random>

template <unsigned long long TICKS>
struct CheckParams
{
    static constexpr unsigned long long numberOfInputNeurons = BPP9000_NUMBER_OF_INPUT_NEURONS;
    static constexpr unsigned long long numberOfOutputNeurons = BPP9000_NUMBER_OF_OUTPUT_NEURONS;
    static constexpr unsigned long long sequenceLength = BPP9000_SEQUENCE_LENGTH;
    static constexpr unsigned long long windowWidth = BPP9000_WINDOW_WIDTH;
    static constexpr unsigned long long maxNumberOfTicks = TICKS;
    static constexpr unsigned long long numberOfNeighbors = BPP9000_NUMBER_OF_NEIGHBORS;
    static constexpr unsigned long long populationThreshold = BPP9000_POPULATION_THRESHOLD;
    static constexpr unsigned long long numberOfMutations = 700;
    static constexpr unsigned int solutionThreshold = BPP9000_SOLUTION_THRESHOLD_DEFAULT;
    static constexpr unsigned long long shiftCap = BPP9000_SHIFT_CAP;
};

template <class Params>
static int check(unsigned cases)
{
    using Miner = score_bpp9000_reference::Miner<Params>;
    constexpr unsigned long long LINKS = Params::populationThreshold * 2;
    auto a = std::make_unique<Miner>(), b = std::make_unique<Miner>();
    auto fast = std::make_unique<FastWalk<Miner, Params>>();
    std::mt19937_64 rng(246);
    unsigned slid = 0, atLimit = 0, timedOut = 0;
    for (unsigned c = 0; c < cases; ++c)
    {
        for (unsigned long long i = 0; i < LINKS; ++i) a->neighborIndices[i] = (unsigned)(rng() % Params::populationThreshold);
        // Targets: the network's own output with some of it flipped, so that it sits
        // near the error where a frame slides on; every third case random instead.
        const unsigned flip = c % 3 == 0 ? 50 : 36 + c % 6;      // per cent
        for (auto& o : a->neuronOut) o = Miner::TRIT_UNKNOWN;
        unsigned long long n = 0;
        for (unsigned long long t = 0; t < Params::maxNumberOfTicks && n < Params::sequenceLength; ++t)
        {
            for (unsigned long long k = 0; k < Params::populationThreshold; ++k)
                a->neuronOut[k] = (unsigned char)((a->neuronOut[a->neighborIndices[k * 2]] + a->neuronOut[a->neighborIndices[k * 2 + 1]]) % 3);
            const unsigned o = a->neuronOut[Miner::outputNeuron];
            if (o != Miner::TRIT_UNKNOWN) a->targetOutputs[n++] = (unsigned char)(o ^ (rng() % 100 < flip ? 1u : 0u));
        }
        for (; n < Params::sequenceLength; ++n) a->targetOutputs[n] = (unsigned char)(rng() & 1);
        for (auto& s : a->mutationSeed) s = rng();
        memcpy(b->neighborIndices, a->neighborIndices, sizeof(a->neighborIndices));
        memcpy(b->targetOutputs, a->targetOutputs, sizeof(a->targetOutputs));
        memcpy(b->mutationSeed, a->mutationSeed, sizeof(a->mutationSeed));

        const unsigned L = 1 + c % 10;
        const unsigned long long K = c % 4 == 0 ? 0 : rng() % 120;
        const unsigned long long limit = c % 5 == 0 ? 0 : (c % 5 == 1 ? 3 : rng() % 169);
        const unsigned long long parentShift = c % 2 ? 0 : limit / 2;
        const auto want = a->computeScoreFromParentShift(parentShift, limit, L, K);
        const auto got = fast->walk(*b, parentShift, limit, L, K);
        const bool same = want.error == got.error && want.shift == got.shift
            && memcmp(a->bestNeighborIndices, b->bestNeighborIndices, sizeof(a->bestNeighborIndices)) == 0;
        std::printf("%s case %2u L=%2u K=%3llu limit=%3llu from %3llu: reference %u/%u fast %u/%u\n", same ? "ok  " : "DIFF",
            c, L, K, limit, parentShift, want.error, want.shift, got.error, got.shift);
        if (!same) return 1;
        slid += want.shift > parentShift;
        atLimit += want.shift == limit && want.error <= Miner::advanceThreshold;
        timedOut += a->parentRating.error == score_engine::Rating::INVALID_ERROR;
    }
    std::printf("all %u walks equal; %u slid, %u ended at the limit, %u began with a network that times out\n",
        cases, slid, atLimit, timedOut);
    return 0;
}

int main()
{
    // The second run cuts the clock to about what a typical network needs (2 of 3
    // ticks emit), so that time-outs, very rare otherwise, happen all the time.
    return check<CheckParams<BPP9000_MAX_NUMBER_OF_TICKS>>(24) || check<CheckParams<13250>>(16);
}
