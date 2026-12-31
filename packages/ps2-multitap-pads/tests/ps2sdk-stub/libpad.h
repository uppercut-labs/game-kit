/* A stand-in for the PS2SDK's libpad.h, for the host test of src/ps2.c only. It declares the names and numbers the
 * glue uses (the numbers are the ones in the public PS2SDK header, ps2dev/ps2sdk ee/rpc/pad/include/libpad.h); the
 * test defines the functions as fakes. It is not the SDK and proves nothing about it beyond the glue's own mapping. */
#ifndef STUB_LIBPAD_H
#define STUB_LIBPAD_H

#define PAD_LEFT 0x0080
#define PAD_DOWN 0x0040
#define PAD_RIGHT 0x0020
#define PAD_UP 0x0010
#define PAD_START 0x0008
#define PAD_R3 0x0004
#define PAD_L3 0x0002
#define PAD_SELECT 0x0001
#define PAD_SQUARE 0x8000
#define PAD_CROSS 0x4000
#define PAD_CIRCLE 0x2000
#define PAD_TRIANGLE 0x1000
#define PAD_R1 0x0800
#define PAD_L1 0x0400
#define PAD_R2 0x0200
#define PAD_L2 0x0100

#define PAD_STATE_DISCONN 0x00
#define PAD_STATE_FINDPAD 0x01
#define PAD_STATE_FINDCTP1 0x02
#define PAD_STATE_EXECCMD 0x05
#define PAD_STATE_STABLE 0x06
#define PAD_STATE_ERROR 0x07

#define PAD_TYPE_DIGITAL 0x4
#define PAD_TYPE_ANALOG 0x5
#define PAD_TYPE_DUALSHOCK 0x7

#define PAD_MODETABLE 4
#define PAD_MMODE_DUALSHOCK 1
#define PAD_MMODE_LOCK 3

struct padButtonStatus {
    unsigned char ok;
    unsigned char mode;
    unsigned short btns;
    unsigned char rjoy_h;
    unsigned char rjoy_v;
    unsigned char ljoy_h;
    unsigned char ljoy_v;
    unsigned char right_p;
    unsigned char left_p;
    unsigned char up_p;
    unsigned char down_p;
    unsigned char triangle_p;
    unsigned char circle_p;
    unsigned char cross_p;
    unsigned char square_p;
    unsigned char l1_p;
    unsigned char r1_p;
    unsigned char l2_p;
    unsigned char r2_p;
    unsigned char unkn16[12];
} __attribute__((packed));

extern int padInit(int mode);
extern int padPortOpen(int port, int slot, void *padArea);
extern unsigned char padRead(int port, int slot, struct padButtonStatus *data);
extern int padGetState(int port, int slot);
extern int padInfoMode(int port, int slot, int infoMode, int index);
extern int padSetMainMode(int port, int slot, int mode, int lock);
extern int padInfoPressMode(int port, int slot);
extern int padEnterPressMode(int port, int slot);

#endif
