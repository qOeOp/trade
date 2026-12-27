/* A process's clock run at a rate from a chosen start, for the loopback tests (tests/live_loopback/clock.py).
 *
 * Preloaded, it answers every clock read with the test's time and divides every timed wait by the rate, so unmodified
 * programs (CPython, Nautilus's Rust) live through an hour in minutes. Set by the environment: LOOPBACK_CLOCK is
 * "RATE MONO_NS WALL_NS": at the real monotonic time MONO_NS the test's wall clock reads WALL_NS. Every process with
 * the same value shares one clock. Without it nothing changes. CPU clocks stay real. */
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

int loopback_clock_on(void) { return on; }

__attribute__((constructor)) static void start(void) {
    unsigned long long mono, wall;
    const char *given = getenv("LOOPBACK_CLOCK");
    if (given && sscanf(given, "%lf %llu %llu", &rate, &mono, &wall) == 3 && rate > 0) base_mono = mono, base_wall = wall, on = 1;
}

static Ns ns(const Spec *t) { return (Ns)t->tv_sec * SECOND + (Ns)t->tv_nsec; }
static Spec spec(Ns n) { return (Spec){.tv_sec = (time_t)(n / SECOND), .tv_nsec = (long)(n % SECOND)}; }
static Ns mono(void) { Ns now = raw(); return on && now > base_mono ? base_mono + (Ns)((double)(now - base_mono) * rate) : now; }
static Ns wall(void) { return base_wall + (mono() - base_mono); }
/* A wait of n of the test's nanoseconds, in real ones: never 0 for a wait that was not. */
static Ns shorter(Ns n) { Ns found = on ? (Ns)((double)n / rate) : n; return n && !found ? 1 : found; }
static int milliseconds(int ms) { return ms > 0 && on ? (int)((double)ms / rate) + 1 : ms; }

#ifdef __linux__
#include <dlfcn.h>
#include <linux/futex.h>
#include <semaphore.h>
#include <stdarg.h>
#include <sys/epoll.h>
#include <sys/syscall.h>
#include <unistd.h>

#define REAL(name) ({ static __typeof__(&name) found; if (!found) found = (__typeof__(&name))dlsym(RTLD_NEXT, #name); found; })

static Ns raw(void) { Spec t; REAL(clock_gettime)(CLOCK_MONOTONIC, &t); return ns(&t); }

/* The real monotonic time of a deadline on the test's wall or monotonic clock. */
static Spec deadline(int is_wall, const Spec *t) {
    Ns at = ns(t), from = is_wall ? base_wall : base_mono;
    return spec(at > from ? base_mono + (Ns)((double)(at - from) / rate) : base_mono);
}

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
    if (flags & TIMER_ABSTIME) { Spec at = deadline(clock == CLOCK_REALTIME, t); return REAL(clock_nanosleep)(CLOCK_MONOTONIC, flags, &at, left); }
    Spec wait = spec(shorter(ns(t)));
    int failed = REAL(clock_nanosleep)(CLOCK_MONOTONIC, 0, &wait, left);
    if (failed == EINTR && left) *left = spec((Ns)((double)ns(left) * rate));
    return failed;
}
int nanosleep(const Spec *t, Spec *left) { int failed = clock_nanosleep(CLOCK_MONOTONIC, 0, t, left); return failed ? errno = failed, -1 : 0; }
unsigned sleep(unsigned seconds) { Spec t = {.tv_sec = seconds}, left; return nanosleep(&t, &left) ? (unsigned)left.tv_sec : 0; }
int usleep(useconds_t micros) { Spec t = spec((Ns)micros * 1000); return nanosleep(&t, NULL); }

int poll(struct pollfd *files, nfds_t n, int ms) { return REAL(poll)(files, n, milliseconds(ms)); }
int ppoll(struct pollfd *files, nfds_t n, const Spec *t, const sigset_t *mask) {
    Spec wait;
    return REAL(ppoll)(files, n, t ? wait = spec(shorter(ns(t))), &wait : NULL, mask);
}
int select(int n, fd_set *restrict in, fd_set *restrict out, fd_set *restrict bad, struct timeval *restrict t) {
    Spec wait;
    if (t) wait = spec(shorter((Ns)t->tv_sec * SECOND + (Ns)t->tv_usec * 1000));
    return pselect(n, in, out, bad, t ? &wait : NULL, NULL);
}
int epoll_wait(int file, struct epoll_event *events, int n, int ms) { return REAL(epoll_wait)(file, events, n, milliseconds(ms)); }
int epoll_pwait(int file, struct epoll_event *events, int n, int ms, const sigset_t *mask) {
    return REAL(epoll_pwait)(file, events, n, milliseconds(ms), mask);
}

int pthread_cond_clockwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict mutex, clockid_t clock, const Spec *restrict t) {
    if (!on) return REAL(pthread_cond_clockwait)(cond, mutex, clock, t);
    Spec at = deadline(clock == CLOCK_REALTIME, t);
    return REAL(pthread_cond_clockwait)(cond, mutex, CLOCK_MONOTONIC, &at);
}
/* The condition's own clock is not readable; its deadline tells: no machine has been up for 30 years. */
int pthread_cond_timedwait(pthread_cond_t *restrict cond, pthread_mutex_t *restrict mutex, const Spec *restrict t) {
    return pthread_cond_clockwait(cond, mutex, t->tv_sec > 946684800 ? CLOCK_REALTIME : CLOCK_MONOTONIC, t);
}
int sem_clockwait(sem_t *restrict sem, clockid_t clock, const Spec *restrict t) {
    if (!on) return REAL(sem_clockwait)(sem, clock, t);
    Spec at = deadline(clock == CLOCK_REALTIME, t);
    return REAL(sem_clockwait)(sem, CLOCK_MONOTONIC, &at);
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
    if (on && number == SYS_futex && a[3]) {
        int operation = (int)a[1] & FUTEX_CMD_MASK;
        if (operation == FUTEX_WAIT) wait = spec(shorter(ns((Spec *)a[3]))), a[3] = (long)&wait;
        else if (operation == FUTEX_WAIT_BITSET)
            wait = deadline(((int)a[1] & FUTEX_CLOCK_REALTIME) != 0, (Spec *)a[3]), a[1] &= ~(long)FUTEX_CLOCK_REALTIME, a[3] = (long)&wait;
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
