/* A stand-in for gl_sdl.c in the context test (lgp-host-context-test): it "makes" an OpenGL context without a display
 * or GPU, so the host's handling of a hardware-render core's context (context_reset, then context_destroy before the
 * game is unloaded) can be checked against the fake core. lgp_gl_proc answers only while the context is open, which lets
 * the fake core tell whether its context was still there when context_destroy came. With LGP_FAKE_GL_REFUSE set it
 * refuses, as gl_none.c does. No framebuffer object, no pixels. */
#include <stdlib.h>

#include "gl.h"

static int open_now;
static char proc_stand_in;

int lgp_gl_open(unsigned major, unsigned minor, FILE *log)
{
    const char *refuse = getenv("LGP_FAKE_GL_REFUSE");
    if (refuse && *refuse) {
        fprintf(log, "GL: the fake context was refused\n");
        return -1;
    }
    fprintf(log, "GL: a fake %u.%u context\n", major, minor);
    open_now = 1;
    return 0;
}

void *lgp_gl_proc(const char *name)
{
    (void)name;
    return open_now ? &proc_stand_in : NULL;
}

void lgp_gl_close(void)
{
    open_now = 0;
}

int lgp_gl_target_open(unsigned width, unsigned height, int depth, int stencil, FILE *log)
{
    (void)width;
    (void)height;
    (void)depth;
    (void)stencil;
    (void)log;
    return -1;
}

uintptr_t lgp_gl_target(void)
{
    return 0;
}

int lgp_gl_read_rgb(unsigned width, unsigned height, uint8_t *rgb)
{
    (void)width;
    (void)height;
    (void)rgb;
    return -1;
}

void lgp_gl_pump(void) {}
