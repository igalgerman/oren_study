/* #6465 LD_PRELOAD shim of the nightly moved-clock run (tools/moved_clock.py): the wall clock reads MOVED_CLOCK_S seconds ahead.
   File times move with it (read +offset, set -offset), so "how old is this file" stays true. The monotonic clock is untouched: sleeps and timeouts are real.
   Not libfaketime: 0.9.10 breaks time.sleep with a real monotonic clock and misses the stat calls of glibc 2.33+ and of node. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdarg.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <utime.h>

#define EPOCHISH 1000000000   /* a deadline above this was built from the wall clock, not from the monotonic one */
#define NEXT(name) static __typeof__(name) *next_##name; if (!next_##name) next_##name = (__typeof__(name) *)dlsym(RTLD_NEXT, #name)

static time_t off(void) {
    static long v; static int read;
    if (!read) { const char *s = getenv("MOVED_CLOCK_S"); v = s ? atol(s) : 0; read = 1; }
    return v;
}
static int wall(clockid_t c) { return c == CLOCK_REALTIME || c == CLOCK_REALTIME_COARSE || c == CLOCK_REALTIME_ALARM; }

/* ---- now ---- */
int clock_gettime(clockid_t c, struct timespec *t) {
    NEXT(clock_gettime); int r = next_clock_gettime(c, t);
    if (!r && wall(c)) t->tv_sec += off();
    return r;
}
int gettimeofday(struct timeval *restrict tv, void *restrict tz) {
    NEXT(gettimeofday); int r = next_gettimeofday(tv, tz);
    if (!r && tv) tv->tv_sec += off();
    return r;
}
time_t time(time_t *p) {
    struct timespec t; clock_gettime(CLOCK_REALTIME, &t);
    if (p) *p = t.tv_sec;
    return t.tv_sec;
}
int timespec_get(struct timespec *t, int base) {
    NEXT(timespec_get); int r = next_timespec_get(t, base);
    if (r == TIME_UTC) t->tv_sec += off();
    return r;
}

/* ---- waits until a wall-clock deadline ---- */
static const struct timespec *real(const struct timespec *t, struct timespec *tmp) {
    if (!t || t->tv_sec < EPOCHISH) return t;
    *tmp = *t; tmp->tv_sec -= off(); return tmp;
}
int clock_nanosleep(clockid_t c, int flags, const struct timespec *req, struct timespec *rem) {
    NEXT(clock_nanosleep); struct timespec tmp;
    return next_clock_nanosleep(c, flags, (flags & TIMER_ABSTIME) && wall(c) ? real(req, &tmp) : req, rem);
}
int sem_timedwait(sem_t *s, const struct timespec *t) { NEXT(sem_timedwait); struct timespec tmp; return next_sem_timedwait(s, real(t, &tmp)); }
int sem_clockwait(sem_t *s, clockid_t c, const struct timespec *t) { NEXT(sem_clockwait); struct timespec tmp; return next_sem_clockwait(s, c, wall(c) ? real(t, &tmp) : t); }
int pthread_cond_timedwait(pthread_cond_t *c, pthread_mutex_t *m, const struct timespec *t) {
    static __typeof__(pthread_cond_timedwait) *next; struct timespec tmp;
    if (!next) next = (__typeof__(next))dlvsym(RTLD_NEXT, "pthread_cond_timedwait", "GLIBC_2.3.2");   /* dlsym alone can give the old 2.2.5 one */
    if (!next) next = (__typeof__(next))dlsym(RTLD_NEXT, "pthread_cond_timedwait");
    return next(c, m, real(t, &tmp));
}
int pthread_cond_clockwait(pthread_cond_t *c, pthread_mutex_t *m, clockid_t k, const struct timespec *t) {
    NEXT(pthread_cond_clockwait); struct timespec tmp; return next_pthread_cond_clockwait(c, m, k, wall(k) ? real(t, &tmp) : t);
}

/* ---- file times, read ---- */
#define SHIFT(b) do { (b)->st_atim.tv_sec += off(); (b)->st_mtim.tv_sec += off(); (b)->st_ctim.tv_sec += off(); } while (0)
#define STAT(name, args, pass, type) \
    int name args { static int (*next) args; if (!next) next = (int (*) args)dlsym(RTLD_NEXT, #name); \
        if (!next) { errno = ENOSYS; return -1; } int r = next pass; if (!r) SHIFT((type *)b); return r; }
STAT(stat, (const char *p, struct stat *b), (p, b), struct stat)
STAT(lstat, (const char *p, struct stat *b), (p, b), struct stat)
STAT(fstat, (int fd, struct stat *b), (fd, b), struct stat)
STAT(fstatat, (int fd, const char *p, struct stat *b, int f), (fd, p, b, f), struct stat)
STAT(stat64, (const char *p, struct stat64 *b), (p, b), struct stat64)
STAT(lstat64, (const char *p, struct stat64 *b), (p, b), struct stat64)
STAT(fstat64, (int fd, struct stat64 *b), (fd, b), struct stat64)
STAT(fstatat64, (int fd, const char *p, struct stat64 *b, int f), (fd, p, b, f), struct stat64)
/* a python built against a glibc older than 2.33 calls these */
STAT(__xstat, (int v, const char *p, struct stat *b), (v, p, b), struct stat)
STAT(__lxstat, (int v, const char *p, struct stat *b), (v, p, b), struct stat)
STAT(__fxstat, (int v, int fd, struct stat *b), (v, fd, b), struct stat)
STAT(__fxstatat, (int v, int fd, const char *p, struct stat *b, int f), (v, fd, p, b, f), struct stat)
STAT(__xstat64, (int v, const char *p, struct stat64 *b), (v, p, b), struct stat64)
STAT(__lxstat64, (int v, const char *p, struct stat64 *b), (v, p, b), struct stat64)
STAT(__fxstat64, (int v, int fd, struct stat64 *b), (v, fd, b), struct stat64)
STAT(__fxstatat64, (int v, int fd, const char *p, struct stat64 *b, int f), (v, fd, p, b, f), struct stat64)

static void shift_x(struct statx *b) {
    b->stx_atime.tv_sec += off(); b->stx_btime.tv_sec += off(); b->stx_ctime.tv_sec += off(); b->stx_mtime.tv_sec += off();
}
int statx(int fd, const char *restrict p, int f, unsigned int m, struct statx *restrict b) {
    NEXT(statx); int r = next_statx(fd, p, f, m, b);
    if (!r) shift_x(b);
    return r;
}
/* node (libuv) calls statx through syscall() */
long syscall(long n, ...) {
    static long (*next)(long, ...); long a[6]; va_list v;
    if (!next) next = (long (*)(long, ...))dlsym(RTLD_NEXT, "syscall");
    va_start(v, n); for (int i = 0; i < 6; i++) a[i] = va_arg(v, long); va_end(v);
    long r = next(n, a[0], a[1], a[2], a[3], a[4], a[5]);
    if (n == SYS_statx && !r) shift_x((struct statx *)a[4]);
    return r;
}

/* ---- file times, set ---- */
static const struct timespec *back_ns(const struct timespec t[2], struct timespec tmp[2]) {
    if (!t) return t;
    for (int i = 0; i < 2; i++) { tmp[i] = t[i]; if (t[i].tv_nsec != UTIME_NOW && t[i].tv_nsec != UTIME_OMIT) tmp[i].tv_sec -= off(); }
    return tmp;
}
static const struct timeval *back_us(const struct timeval t[2], struct timeval tmp[2]) {
    if (!t) return t;
    for (int i = 0; i < 2; i++) { tmp[i] = t[i]; tmp[i].tv_sec -= off(); }
    return tmp;
}
int utimensat(int fd, const char *p, const struct timespec t[2], int f) { NEXT(utimensat); struct timespec tmp[2]; return next_utimensat(fd, p, back_ns(t, tmp), f); }
int futimens(int fd, const struct timespec t[2]) { NEXT(futimens); struct timespec tmp[2]; return next_futimens(fd, back_ns(t, tmp)); }
int utimes(const char *p, const struct timeval t[2]) { NEXT(utimes); struct timeval tmp[2]; return next_utimes(p, back_us(t, tmp)); }
int lutimes(const char *p, const struct timeval t[2]) { NEXT(lutimes); struct timeval tmp[2]; return next_lutimes(p, back_us(t, tmp)); }
int futimes(int fd, const struct timeval t[2]) { NEXT(futimes); struct timeval tmp[2]; return next_futimes(fd, back_us(t, tmp)); }
int futimesat(int fd, const char *p, const struct timeval t[2]) { NEXT(futimesat); struct timeval tmp[2]; return next_futimesat(fd, p, back_us(t, tmp)); }
int utime(const char *p, const struct utimbuf *t) {
    NEXT(utime); struct utimbuf tmp;
    if (t) { tmp.actime = t->actime - off(); tmp.modtime = t->modtime - off(); t = &tmp; }
    return next_utime(p, t);
}
