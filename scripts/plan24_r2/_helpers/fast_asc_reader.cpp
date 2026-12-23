#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <charconv>

static int read_whole_file(const char* path, char*& data, size_t& size) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return -1;
    struct stat st;
    fstat(fd, &st);
    size = (size_t)st.st_size;
    void* m = mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (m == MAP_FAILED) return -2;
    data = (char*)m;
    return 0;
}

static void close_map(char* data, size_t size) { munmap(data, size); }

// out 必须分配至少 nrows*ncols 个 double；若 out==nullptr 则只统计不落数组
extern "C" int read_asc_c(const char* path, double* out, long* meta) {
    char* buf = nullptr; size_t sz = 0;
    if (read_whole_file(path, buf, sz) != 0) return -1;
    char* p = buf; char* end = buf + sz;
    int nrows = 0, ncols = 0;
    for (int i = 0; i < 6 && p < end; ++i) {
        char* nl = (char*)memchr(p, '\n', end - p);
        if (!nl) break;
        if (memcmp(p, "ncols", 5) == 0) ncols = atoi(p + 6);
        else if (memcmp(p, "nrows", 5) == 0) nrows = atoi(p + 6);
        p = nl + 1;
    }
    long n = (long)nrows * ncols;
    double mn = 1e300, mx = -1e300, sum = 0.0;
    int nan_n = 0, inf_n = 0, neg_n = 0;
    for (long k = 0; k < n && p < end; ++k) {
        while (p < end && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) ++p;
        if (p >= end) { close_map(buf, sz); return -4; }
        double v = 0.0;
        auto res = std::from_chars((const char*)p, (const char*)end, v);
        if (res.ec != std::errc()) {
            v = strtod(p, &p);
        } else {
            p = (char*)res.ptr;
        }
        if (out) out[k] = v;
        sum += v;
        if (v != v) ++nan_n;
        else if (v > 1e308 || v < -1e308) ++inf_n;
        if (v < -1e-9) ++neg_n;
        if (v < mn) mn = v;
        if (v > mx) mx = v;
    }
    close_map(buf, sz);
    if (meta) {
        meta[0] = nrows; meta[1] = ncols;
        *(double*)(&meta[2]) = sum; *(double*)(&meta[3]) = mn; *(double*)(&meta[4]) = mx;
        meta[5] = nan_n; meta[6] = inf_n; meta[7] = neg_n;
    }
    return 0;
}
