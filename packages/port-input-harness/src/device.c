/* Virtual controllers (pih.h). */
#include <stdlib.h>
#include <string.h>

#include "pih/pih.h"

struct PihDevice {
    const PihProfile *profile;
    SDL_JoystickID id;
    SDL_Joystick *joy;
    unsigned rumble_calls;
    int rumble_low, rumble_high;
    int hat_held[4];
};

static bool SDLCALL on_rumble(void *ud, Uint16 lo, Uint16 hi)
{
    PihDevice *d = ud;

    d->rumble_calls++;
    d->rumble_low = lo;
    d->rumble_high = hi;
    return true;
}

static void rest_axes(PihDevice *d)
{
    int i;

    for (i = 0; i < d->profile->ncontrols; i++) {
        const PihControl *c = &d->profile->controls[i];

        if (c->type == PIH_AXIS) {
            SDL_SetJoystickVirtualAxis(d->joy, c->index, (Sint16)c->rest);
        }
    }
}

PihDevice *pih_attach(const PihProfile *p)
{
    SDL_VirtualJoystickDesc desc;
    SDL_VirtualJoystickTouchpadDesc pads[PIH_MAX_TOUCHPADS];
    SDL_VirtualJoystickSensorDesc sensors[PIH_MAX_SENSORS];
    int i;
    PihDevice *d = calloc(1, sizeof(*d));

    if (!d) {
        return NULL;
    }
    d->profile = p;
    SDL_INIT_INTERFACE(&desc);
    desc.vendor_id = p->vendor;
    desc.product_id = p->product;
    desc.name = p->device_name[0] ? p->device_name : p->name;
    desc.userdata = d;
    desc.Rumble = on_rumble;
    desc.type = p->joytype;
    if (p->gamepad) {
        desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
        desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
        desc.button_mask = (1u << SDL_GAMEPAD_BUTTON_COUNT) - 1;
        desc.axis_mask = (1u << SDL_GAMEPAD_AXIS_COUNT) - 1;
    } else {
        desc.naxes = (Uint16)p->naxes;
        desc.nbuttons = (Uint16)p->nbuttons;
        desc.nhats = (Uint16)p->nhats;
    }
    memset(pads, 0, sizeof(pads));
    for (i = 0; i < p->ntouchpads; i++) {
        pads[i].nfingers = (Uint16)p->fingers[i];
    }
    for (i = 0; i < p->nsensors; i++) {
        sensors[i].type = p->sensors[i];
        sensors[i].rate = 0.0f;
    }
    desc.ntouchpads = (Uint16)p->ntouchpads;
    desc.touchpads = p->ntouchpads ? pads : NULL;
    desc.nsensors = (Uint16)p->nsensors;
    desc.sensors = p->nsensors ? sensors : NULL;
    d->id = SDL_AttachVirtualJoystick(&desc);
    if (!d->id) {
        free(d);
        return NULL;
    }
    d->joy = SDL_OpenJoystick(d->id);
    if (!d->joy) {
        SDL_DetachVirtualJoystick(d->id);
        free(d);
        return NULL;
    }
    rest_axes(d);
    return d;
}

void pih_detach(PihDevice *d)
{
    if (!d) {
        return;
    }
    SDL_CloseJoystick(d->joy);
    SDL_DetachVirtualJoystick(d->id);
    free(d);
}

const PihProfile *pih_profile(const PihDevice *d)
{
    return d->profile;
}

SDL_JoystickID pih_id(const PihDevice *d)
{
    return d->id;
}

SDL_Joystick *pih_joystick(const PihDevice *d)
{
    return d->joy;
}

void pih_set_control(PihDevice *d, const PihControl *c, int down)
{
    switch (c->type) {
    case PIH_BUTTON:
        SDL_SetJoystickVirtualButton(d->joy, c->index, down != 0);
        break;
    case PIH_AXIS:
        SDL_SetJoystickVirtualAxis(d->joy, c->index, (Sint16)(down ? c->value : c->rest));
        break;
    case PIH_HAT: {
        int *h = &d->hat_held[c->index & 3];

        *h = down ? (*h | c->value) : (*h & ~c->value);
        SDL_SetJoystickVirtualHat(d->joy, c->index, (Uint8)*h);
        break;
    }
    }
}

int pih_press(PihDevice *d, const char *control, int down)
{
    const PihControl *c = pih_find_control(d->profile, control);

    if (!c) {
        return 0;
    }
    pih_set_control(d, c, down);
    return 1;
}

void pih_release_all(PihDevice *d)
{
    int i;

    for (i = 0; i < d->profile->ncontrols; i++) {
        pih_set_control(d, &d->profile->controls[i], 0);
    }
}

/* 0, 128 and 255 to -32768, 0 and 32767: 127 steps up reach as far as 128 steps down. */
static Sint16 stick_axis(uint8_t v)
{
    return (Sint16)(v < 128 ? (v - 128) * 256 : (v - 128) * 32767 / 127);
}

void pih_stick(PihDevice *d, int which, uint8_t x, uint8_t y)
{
    int ax = d->profile->gamepad ? (which ? SDL_GAMEPAD_AXIS_RIGHTX : SDL_GAMEPAD_AXIS_LEFTX) : 2 * (which ? 1 : 0);

    SDL_SetJoystickVirtualAxis(d->joy, ax, stick_axis(x));
    SDL_SetJoystickVirtualAxis(d->joy, ax + 1, stick_axis(y));
}

int pih_trigger(PihDevice *d, int which, uint8_t value)
{
    return d->profile->gamepad &&
           SDL_SetJoystickVirtualAxis(d->joy, which ? SDL_GAMEPAD_AXIS_RIGHT_TRIGGER : SDL_GAMEPAD_AXIS_LEFT_TRIGGER,
                                      (Sint16)(value * 257 - 32768));
}

int pih_touch(PihDevice *d, int touchpad, int finger, int down, float x, float y)
{
    const PihProfile *p = d->profile;

    return touchpad >= 0 && touchpad < p->ntouchpads && finger >= 0 && finger < p->fingers[touchpad] &&
           SDL_SetJoystickVirtualTouchpad(d->joy, touchpad, finger, down != 0, x, y, down ? 1.0f : 0.0f);
}

int pih_sensor(PihDevice *d, SDL_SensorType type, float x, float y, float z)
{
    const float v[3] = { x, y, z };
    int i;

    for (i = 0; i < d->profile->nsensors; i++) {
        if (d->profile->sensors[i] == type) {
            int sent = SDL_SendJoystickVirtualSensorData(d->joy, type, SDL_GetTicksNS(), v, 3);

            /*
             * Before 3.2.22 SDL keeps room for one waiting reading and writes the next one past it, so the reading is
             * delivered at once.
             */
            if (SDL_GetVersion() < SDL_VERSIONNUM(3, 2, 22)) {
                SDL_UpdateJoysticks();
            }
            return sent;
        }
    }
    return 0;
}

void pih_raw_axis(PihDevice *d, int axis, int value)
{
    SDL_SetJoystickVirtualAxis(d->joy, axis, (Sint16)value);
}

unsigned pih_rumble_calls(const PihDevice *d)
{
    return d->rumble_calls;
}

unsigned pih_rumble_last(const PihDevice *d, int *low, int *high)
{
    if (low) {
        *low = d->rumble_low;
    }
    if (high) {
        *high = d->rumble_high;
    }
    return d->rumble_calls;
}
