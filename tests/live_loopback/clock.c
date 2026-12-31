/* A process's clock run at a rate from a chosen start, for the loopback tests (tests/live_loopback/clock.py).
 *
 * Preloaded, it answers every clock read with the test's time and divides every timed wait by the rate, so unmodified
 * programs (CPython, Nautilus's Rust) live through an hour in minutes. Set by the environment: LOOPBACK_CLOCK is
 * "RATE MONO_NS WALL_NS": at the real monotonic time MONO_NS the test's wall clock reads WALL_NS. Every process with
 * the same value shares one clock. Without it nothing changes. CPU clocks stay real.
 *
 * A fourth word (Linux) names a file the processes of that clock map: time then passes only while loopback_clock_beat, in a
 * process of its own, renews it from every CPU, and at most LEASE at a time. A machine that stops for a second (Docker Desktop's
 * VM under load: up to 3 s) then costs the test's clock nothing, where at ten times it would make every input ten seconds late.
 * The renewing threads run at a real-time priority: a program that takes every CPU, or all its container may use, does not stop
 * the clock, and is late. A clock nobody has renewed for LOST ends the processes on it. */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/select.h>
#include <sys/time.h>
#include <time.h>

typedef struct timespec Spec;
typedef uint64_t Ns;
#define SECOND 1000000000ull

static int on;
static double rate = 1;
static Ns base_mono, base_wall;
static Ns raw(void);
#define LEASE (10 * 1000 * 1000ull)
#define LOST (60 * SECOND)
/* The held clock: at real[turn % 2] the test's monotonic clock read test[turn % 2]; the other pair is written before `turn` names it. */
typedef struct { Ns turn, real[2], test[2], held, longest; } Held;
static Held *held;
static char held_path[4096];

int loopback_clock_on(void) { return on; }

__attribute__((constructor)) static void start(void) {
    unsigned long long mono, wall;
    const char *given = getenv("LOOPBACK_CLOCK");
    if (given && sscanf(given, "%lf %llu %llu %4095s", &rate, &mono, &wall, held_path) >= 3 && rate > 0) base_mono = mono, base_wall = wall, on = 1;
}

#define FOREVER (4000000000ull * SECOND) /* a longer wait is this long, so that a sum with it does not wrap */
static Ns ns(const Spec *t) { return t->tv_sec >= (time_t)(FOREVER / SECOND) ? FOREVER : (Ns)t->tv_sec * SECOND + (Ns)t->tv_nsec; }
static Spec spec(Ns n) { return (Spec){.tv_sec = (time_t)(n / SECOND), .tv_nsec = (long)(n % SECOND)}; }
static Ns held_mono(void) {
    for (;;) {
        Ns turn = __atomic_load_n(&held->turn, __ATOMIC_ACQUIRE);
        Ns real = __atomic_load_n(&held->real[turn % 2], __ATOMIC_RELAXED), test = __atomic_load_n(&held->test[turn % 2], __ATOMIC_RELAXED);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (__atomic_load_n(&held->turn, __ATOMIC_RELAXED) != turn) continue;
        Ns now = raw(), gone = now > real ? now - real : 0;
        if (gone > LOST) { fprintf(stderr, "loopback clock: nobody has renewed %s for %llu s\n", held_path, gone / SECOND); abort(); }
        return test + (Ns)((double)(gone < LEASE ? gone : LEASE) * rate);
    }
}
static Ns mono(void) { if (held) return held_mono(); Ns now = raw(); return on && now > base_mono ? base_mono + (Ns)((double)(now - base_mono) * rate) : now; }
static Ns wall(void) { return base_wall + (mono() - base_mono); }
/* A wait of n of the test's nanoseconds, in real ones: never 0 for a wait that was not. */
static Ns shorter(Ns n) { Ns found = on ? (Ns)((double)n / rate) : n; return n && !found ? 1 : found; }
static int milliseconds(int ms) { return ms > 0 && on ? (int)((double)ms / rate) + 1 : ms; }

#ifdef __linux__
#include <dlfcn.h>
#include <fcntl.h>
#include <linux/futex.h>
#include <semaphore.h>
#include <stdarg.h>
#include <sys/epoll.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

#define REAL(name) ({ static __typeof__(&name) found; if (!found) found = (__typeof__(&name))dlsym(RTLD_NEXT, #name); found; })

static Ns raw(void) { Spec t; REAL(clock_gettime)(CLOCK_MONOTONIC, &t); return ns(&t); }

static Held *map(const char *path) {
    int file = open(path, O_RDWR);
    void *found = file < 0 ? MAP_FAILED : mmap(NULL, sizeof(Held), PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
    if (found == MAP_FAILED) { fprintf(stderr, "loopback clock: cannot map %s\n", path); abort(); }
    close(file);
    return found;
}
__attribute__((constructor)) static void hold(void) {
    const char *given = getenv("LOOPBACK_CLOCK"); /* read again: constructors run in no promised order */
    char path[4096];
    if (given && sscanf(given, "%*s %*s %*s %4095s", path) == 1) held = map(path);
}

static Ns beats[1024]; /* when each CPU last ran its thread */
static void pause_ms(void) { Spec t = {.tv_nsec = 1000000}; REAL(clock_nanosleep)(CLOCK_MONOTONIC, 0, &t, NULL); }
static void *beat(void *given) {
    long cpu = (long)given;
    unsigned long mask[16] = {0};
    mask[cpu / (8 * sizeof *mask)] = 1ul << cpu % (8 * sizeof *mask);
    REAL(syscall)(SYS_sched_setaffinity, 0, sizeof mask, mask);
    for (;;) { __atomic_store_n(&beats[cpu], raw(), __ATOMIC_RELAXED); pause_ms(); }
    return NULL;
}
/* Renew the held clock of `path` while every CPU runs, until the process that started this one ends. Returns at once, with an
 * errno, where it may not have the priority that keeps the tested program from stopping the clock. */
int loopback_clock_beat(const char *path, double at_rate, int parent, int priority) { /* 0: none, for a test of the clock itself */
    /* &priority is a struct sched_param; the threads below inherit it */
    if (priority && REAL(syscall)(SYS_sched_setscheduler, 0, 1 /* SCHED_FIFO */, &priority)) return errno;
    unsigned long mask[16] = {0};
    Held *kept = map(path);
    int cpus[1024], n = 0;
    REAL(syscall)(SYS_sched_getaffinity, 0, sizeof mask, mask);
    for (long cpu = 0; cpu < 1024; cpu++)
        if (mask[cpu / (8 * sizeof *mask)] >> cpu % (8 * sizeof *mask) & 1) {
            pthread_t thread;
            beats[cpu] = raw();
            if (pthread_create(&thread, NULL, beat, (void *)cpu)) abort();
            cpus[n++] = (int)cpu;
        }
    while (getppid() == parent) {
        Ns now = raw(), turn = kept->turn, real = kept->real[turn % 2], gone = now > real ? now - real : 0;
        int all = 1;
        for (int i = 0; i < n; i++) { Ns last = __atomic_load_n(&beats[cpus[i]], __ATOMIC_RELAXED); all &= now < last + LEASE; }
        if (all) {
            Ns counted = gone < LEASE ? gone : LEASE, lost = gone - counted;
            __atomic_store_n(&kept->real[(turn + 1) % 2], now, __ATOMIC_RELAXED);
            __atomic_store_n(&kept->test[(turn + 1) % 2], kept->test[turn % 2] + (Ns)((double)counted * at_rate), __ATOMIC_RELAXED);
            __atomic_store_n(&kept->turn, turn + 1, __ATOMIC_RELEASE);
            kept->held += lost;
            if (lost > kept->longest) kept->longest = lost;
        }
        pause_ms();
    }
    return 0;
}

/* A deadline on the test's wall or monotonic clock: on its monotonic one, and as the real monotonic time. */
static Ns until(int is_wall, const Spec *t) { Ns at = ns(t); return !is_wall ? at : at > base_wall ? base_mono + (at - base_wall) : base_mono; }
static Spec deadline(int is_wall, const Spec *t) {
    Ns at = until(is_wall, t);
    if (held) { Ns now = mono(); return spec(raw() + (at > now ? shorter(at - now) : 0)); }
    return spec(at > base_mono ? base_mono + (Ns)((double)(at - base_mono) / rate) : base_mono);
}
/* A timed wait ends at the real time its length gave it; on a held clock that may be early. Then it waits for the rest. */
static int early(Ns until) { return held && mono() < until; }
static int left_ms(Ns end) { Ns now = mono(); return now < end ? (int)((end - now + 999999) / 1000000) : 0; }

int clock_gettime(clockid_t clock, Spec *t) {
    if (on && (clock == CLOCK_REALTIME || clock == CLOCK_REALTIME_COARSE)) return *t = spec(wall()), 0;
    if (on && (clock == CLOCK_MONOTONIC || clock == CLOCK_MONOTONIC_RAW || clock == CLOCK_MONOTONIC_COARSE || clock == CLOCK_BOOTTIME))
        return *t = spec(mono()), 0;
    return REAL(clock_gettime)(clock, t);
}
int gettimeofday(struct timeval *restrict t, void *restrict zone) {
    Spec now;
    (void)zone;
    clock_gettime(CLOCK_REALTIME, &now);
    return *t = (struct timeval){now.tv_sec, now.tv_nsec / 1000}, 0;
}
time_t time(time_t *t) { Spec now; clock_gettime(CLOCK_REALTIME, &now); if (t) *t = now.tv_sec; return now.tv_sec; }

int clock_nanosleep(clockid_t clock, int flags, const Spec *t, Spec *left) {
    if (!on || (clock != CLOCK_REALTIME && clock != CLOCK_MONOTONIC)) return REAL(clock_nanosleep)(clock, flags, t, left);
    int failed, absolute = flags & TIMER_ABSTIME;
    Ns end = absolute ? until(clock == CLOCK_REALTIME, t) : mono() + ns(t);
    do {
        Spec at = absolute ? deadline(clock == CLOCK_REALTIME, t) : spec(0);
        if (!absolute) { Ns now = mono(); at = spec(end > now ? shorter(end - now) : 0); }
        failed = REAL(clock_nanosleep)(CLOCK_MONOTONIC, flags, &at, left);
    } while (!failed && early(end));
    if (failed == EINTR && left && !absolute) *left = spec((Ns)((double)ns(left) * rate));
    return failed;
}
int nanosleep(const Spec *t, Spec *left) { int failed = clock_nanosleep(CLOCK_MONOTONIC, 0, t, left); return failed ? errno = failed, -1 : 0; }
unsigned sleep(unsigned seconds) { Spec t = {.tv_sec = seconds}, left; return nanosleep(&t, &left) ? (unsigned)left.tv_sec : 0; }
int usleep(useconds_t micros) { Spec t = spec((Ns)micros * 1000); return nanosleep(&t, NULL); }

int poll(struct pollfd *files, nfds_t n, int ms) {
    Ns end = ms > 0 ? mono() + (Ns)ms * 1000000 : 0;
    int found = REAL(poll)(files, n, milliseconds(ms));
    while (!found && ms > 0 && early(end)) found = REAL(poll)(files, n, milliseconds(left_ms(end)));
    return found;
}
int ppoll(struct pollfd *files, nfds_t n, const Spec *t, const sigset_t *mask) {
    if (!t) return REAL(ppoll)(files, n, NULL, mask);
    Ns length = ns(t), end = mono() + length;
    for (;;) {
        Spec wait = spec(shorter(length));
        int found = REAL(ppoll)(files, n, &wait, mask);
        if (found || !early(end)) return found;
        Ns now = mono();
        length = end > now ? end - now : 1;
    }
}
int select(int n, fd_set *restrict in, fd_set *restrict out, fd_set *restrict bad, struct timeval *restrict t) {
    if (!t) return pselect(n, in, out, bad, NULL, NULL);
    fd_set asked[3];
    if (in) asked[0] = *in;
    if (out) asked[1] = *out;
    if (bad) asked[2] = *bad;
    Ns length = (Ns)t->tv_sec * SECOND + (Ns)t->tv_usec * 1000, end = mono() + length;
    for (;;) {
        Spec wait = spec(shorter(length));
        int found = pselect(n, in, out, bad, &wait, NULL);
        if (found || !early(end)) return found;
        if (in) *in = asked[0];
        if (out) *out = asked[1];
        if (bad) *bad = asked[2];
        Ns now = mono();
        length = end > now ? end - now : 1;
    }
}
int epoll_pwait(int file, struct epoll_event *events, int n, int ms, const sigset_t *mask) {
    Ns end = ms > 0 ? mono() + (Ns)ms * 1000000 : 0;
    int found = REAL(epoll_pwait)(file, events, n, milliseconds(ms), mask);
    while (!found && ms > 0 && early(end)) found = REAL(epoll_pwait)(file, events, n, milliseconds(left_ms(end)), mask);
    return found;
}
int epoll_wait(int file, struct epoll_event *events, int n, int ms) { return epoll_pwait(file, events, n, ms, NULL); }

/* A condition's early end is a spurious wake, which its caller must expect: waiting on here could miss a signal sent meanwhile. */
int pthread_cond_clockwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict mutex, clockid_t clock, const Spec *restrict t) {
    if (!on) return REAL(pthread_cond_clockwait)(cond, mutex, clock, t);
    Spec at = deadline(clock == CLOCK_REALTIME, t);
    int failed = REAL(pthread_cond_clockwait)(cond, mutex, CLOCK_MONOTONIC, &at);
    return failed == ETIMEDOUT && early(until(clock == CLOCK_REALTIME, t)) ? 0 : failed;
}
/* The condition's own clock is not readable; its deadline tells: no machine has been up for 30 years. */
int pthread_cond_timedwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict mutex, const Spec *restrict t) {
    return pthread_cond_clockwait(cond, mutex, t->tv_sec > 946684800 ? CLOCK_REALTIME : CLOCK_MONOTONIC, t);
}
int sem_clockwait(sem_t *restrict sem, clockid_t clock, const Spec *restrict t) {
    if (!on) return REAL(sem_clockwait)(sem, clock, t);
    int failed;
    do {
        Spec at = deadline(clock == CLOCK_REALTIME, t);
        failed = REAL(sem_clockwait)(sem, CLOCK_MONOTONIC, &at);
    } while (failed && errno == ETIMEDOUT && early(until(clock == CLOCK_REALTIME, t)));
    return failed;
}
int sem_timedwait(sem_t *restrict sem, const Spec *restrict t) { return sem_clockwait(sem, CLOCK_REALTIME, t); }

/* Rust's locks and parked threads wait by the futex system call itself. */
long syscall(long number, ...) {
    long a[6];
    Spec wait;
    va_list given;
    va_start(given, number);
    for (int i = 0; i < 6; i++) a[i] = va_arg(given, long);
    va_end(given);
    if (on && number == SYS_clock_gettime) return clock_gettime((clockid_t)a[0], (Spec *)a[1]);
    int operation = (int)a[1] & FUTEX_CMD_MASK;
    if (on && number == SYS_futex && a[3] && (operation == FUTEX_WAIT || operation == FUTEX_WAIT_BITSET)) {
        Spec *t = (Spec *)a[3];
        int is_wall = ((int)a[1] & FUTEX_CLOCK_REALTIME) != 0;
        Ns end = operation == FUTEX_WAIT ? mono() + ns(t) : until(is_wall, t);
        long found;
        if (operation == FUTEX_WAIT_BITSET) a[1] &= ~(long)FUTEX_CLOCK_REALTIME;
        do {
            Ns now = mono();
            wait = operation == FUTEX_WAIT ? spec(end > now ? shorter(end - now) : 0) : deadline(is_wall, t);
            found = REAL(syscall)(number, a[0], a[1], a[2], (long)&wait, a[4], a[5]);
        } while (found && errno == ETIMEDOUT && early(end));
        return found;
    }
    return REAL(syscall)(number, a[0], a[1], a[2], a[3], a[4], a[5]);
}
#endif

#ifdef __APPLE__
#include <mach/mach_time.h>
#include <sys/event.h>

static mach_timebase_info_data_t base;
static Ns raw(void) { if (!base.denom) mach_timebase_info(&base); return (Ns)((__uint128_t)mach_continuous_time() * base.numer / base.denom); }

static uint64_t my_absolute(void) { Ns now = mono(); return (uint64_t)((__uint128_t)now * base.denom / base.numer); }
static int my_gettime(clockid_t clock, Spec *t) {
    if (on && clock == CLOCK_REALTIME) return *t = spec(wall()), 0;
    if (on && clock != CLOCK_PROCESS_CPUTIME_ID && clock != CLOCK_THREAD_CPUTIME_ID) return *t = spec(mono()), 0;
    return clock_gettime(clock, t);
}
static uint64_t my_gettime_ns(clockid_t clock) { Spec t; return my_gettime(clock, &t) ? 0 : ns(&t); }
static int my_timeofday(struct timeval *t, void *zone) {
    if (!on) return gettimeofday(t, zone);
    Ns now = wall();
    return *t = (struct timeval){(time_t)(now / SECOND), (suseconds_t)(now % SECOND / 1000)}, 0;
}
static int my_nanosleep(const Spec *t, Spec *left) {
    Spec wait = spec(shorter(ns(t)));
    int failed = nanosleep(&wait, left);
    if (failed && left && on) *left = spec((Ns)((double)ns(left) * rate));
    return failed;
}
static int my_kevent(int queue, const struct kevent *changes, int n, struct kevent *events, int m, const Spec *t) {
    Spec wait;
    return kevent(queue, changes, n, events, m, t ? wait = spec(shorter(ns(t))), &wait : NULL);
}
extern int select_ext(int, fd_set *, fd_set *, fd_set *, struct timeval *) __asm("_select$DARWIN_EXTSN");
static int my_select(int n, fd_set *in, fd_set *out, fd_set *bad, struct timeval *t) {
    struct timeval wait;
    if (t) { Ns real = shorter((Ns)t->tv_sec * SECOND + (Ns)t->tv_usec * 1000); wait = (struct timeval){(time_t)(real / SECOND), (suseconds_t)(real % SECOND / 1000)}; }
    return select_ext(n, in, out, bad, t ? &wait : NULL);
}
static int my_poll(struct pollfd *files, nfds_t n, int ms) { return poll(files, n, milliseconds(ms)); }
static int my_cond_relative(pthread_cond_t *cond, pthread_mutex_t *mutex, const Spec *t) {
    Spec wait = spec(shorter(ns(t)));
    return pthread_cond_timedwait_relative_np(cond, mutex, &wait);
}
static int my_cond(pthread_cond_t *cond, pthread_mutex_t *mutex, const Spec *t) {
    if (!on) return pthread_cond_timedwait(cond, mutex, t);
    Ns at = ns(t), now = wall();
    Spec wait = spec(at > now ? shorter(at - now) : 0);
    return pthread_cond_timedwait_relative_np(cond, mutex, &wait);
}
/* Rust's parked threads. */
extern int __ulock_wait(uint32_t, void *, uint64_t, uint32_t);
extern int __ulock_wait2(uint32_t, void *, uint64_t, uint64_t, uint64_t);
static int my_ulock(uint32_t operation, void *at, uint64_t value, uint32_t micros) {
    return __ulock_wait(operation, at, value, micros && on ? (uint32_t)((double)micros / rate) + 1 : micros);
}
static int my_ulock2(uint32_t operation, void *at, uint64_t value, uint64_t wait, uint64_t value2) {
    return __ulock_wait2(operation, at, value, shorter(wait), value2);
}

#define REPLACE(mine, theirs) {(const void *)(mine), (const void *)(theirs)}
__attribute__((used, section("__DATA,__interpose"))) static const struct { const void *mine, *theirs; } replaced[] = {
    REPLACE(my_absolute, mach_absolute_time), REPLACE(my_gettime, clock_gettime), REPLACE(my_gettime_ns, clock_gettime_nsec_np),
    REPLACE(my_timeofday, gettimeofday), REPLACE(my_nanosleep, nanosleep), REPLACE(my_kevent, kevent),
    REPLACE(my_select, select_ext), REPLACE(my_poll, poll), REPLACE(my_cond_relative, pthread_cond_timedwait_relative_np),
    REPLACE(my_cond, pthread_cond_timedwait), REPLACE(my_ulock, __ulock_wait), REPLACE(my_ulock2, __ulock_wait2)};
#endif
