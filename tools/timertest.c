/* Measures what Sleep(1) actually costs under this Wine, with and without
 * timeBeginPeriod(1). leonida calls timeBeginPeriod(1) (runtime.rs:246-275)
 * but nobody has verified the granularity it actually achieves under Flatpak
 * Wine. The title's audio mixer sleeps ~4 ms per 5.3 ms block, so if Sleep(1)
 * returns in 15.6 ms the mixer runs ~3x slow. No GPU, no game. */
#include <windows.h>
#include <stdio.h>

static double bench(int n) {
    LARGE_INTEGER f, a, b; QueryPerformanceFrequency(&f);
    double tot = 0.0, worst = 0.0;
    for (int i = 0; i < n; i++) {
        QueryPerformanceCounter(&a); Sleep(1); QueryPerformanceCounter(&b);
        double ms = (double)(b.QuadPart - a.QuadPart) * 1000.0 / (double)f.QuadPart;
        tot += ms; if (ms > worst) worst = ms;
    }
    printf("      worst single wait: %.3f ms\n", worst);
    return tot / n;
}

int main(void) {
    LARGE_INTEGER f; QueryPerformanceFrequency(&f);
    printf("  QPC frequency: %lld Hz\n", (long long)f.QuadPart);
    printf("  --- WITHOUT timeBeginPeriod ---\n");
    printf("      Sleep(1) average: %.3f ms\n", bench(200));
    MMRESULT r = timeBeginPeriod(1);
    printf("  --- WITH timeBeginPeriod(1) (returned %u, 0=TIMERR_NOERROR) ---\n", (unsigned)r);
    printf("      Sleep(1) average: %.3f ms\n", bench(200));
    timeEndPeriod(1);
    printf("  INTERPRETATION: ~1-2 ms = fine. ~15.6 ms = coarse ticks, mixer runs ~3x slow.\n");
    return 0;
}
