/* pih-selftest: a made-up port, so the harness is tested without any game, and an example of an adapter.
 *
 * The "port" is a small input layer: SDL gamepads and joysticks to two players' state words, the first
 * controller player 1, the second player 2, a third player 1 again. selftest.map says what each control gives.
 * A real port's adapter does the same three things: open its input layer, pump it, read a player's state. */
#include <stdlib.h>
#include <string.h>

#include "pih/pihrun.h"

#define MAXDEV 8

typedef struct {
    SDL_JoystickID id;
    SDL_Gamepad *gp;
    SDL_Joystick *joy;
    int player;
} Dev;

typedef struct {
    Dev dev[MAXDEV];
    int n;
} Layer;

static void *st_open(void *user)
{
    (void)user;
    return calloc(1, sizeof(Layer));
}

static void st_close(void *user, void *in)
{
    Layer *l = in;
    int i;

    (void)user;
    for (i = 0; i < l->n; i++) {
        if (l->dev[i].gp) {
            SDL_CloseGamepad(l->dev[i].gp);
        } else {
            SDL_CloseJoystick(l->dev[i].joy);
        }
    }
    free(l);
}

static void add(Layer *l, SDL_JoystickID id, int gamepad)
{
    int i, used[2] = { 0, 0 };
    Dev *d;

    for (i = 0; i < l->n; i++) {
        if (l->dev[i].id == id) {
            return;
        }
        used[l->dev[i].player] = 1;
    }
    if (l->n == MAXDEV) {
        return;
    }
    d = &l->dev[l->n];
    memset(d, 0, sizeof(*d));
    d->id = id;
    d->gp = gamepad ? SDL_OpenGamepad(id) : NULL;
    d->joy = gamepad ? NULL : SDL_OpenJoystick(id);
    if (!d->gp && !d->joy) {
        return;   /* it went before the port looked */
    }
    d->player = !used[0] ? 0 : !used[1] ? 1 : 0;
    l->n++;
}

static void st_pump(void *user, void *in)
{
    Layer *l = in;
    SDL_Event e;
    int i;

    (void)user;
    SDL_UpdateJoysticks();
    while (SDL_PollEvent(&e)) {
        if (e.type == SDL_EVENT_GAMEPAD_ADDED) {
            add(l, e.gdevice.which, 1);
        } else if (e.type == SDL_EVENT_JOYSTICK_ADDED && !SDL_IsGamepad(e.jdevice.which)) {
            add(l, e.jdevice.which, 0);
        } else if (e.type == SDL_EVENT_GAMEPAD_REMOVED || e.type == SDL_EVENT_JOYSTICK_REMOVED) {
            SDL_JoystickID id = e.type == SDL_EVENT_GAMEPAD_REMOVED ? e.gdevice.which : e.jdevice.which;

            for (i = 0; i < l->n; i++) {
                if (l->dev[i].id == id) {
                    if (l->dev[i].gp) {
                        SDL_CloseGamepad(l->dev[i].gp);
                    } else {
                        SDL_CloseJoystick(l->dev[i].joy);
                    }
                    l->dev[i] = l->dev[--l->n];
                    break;
                }
            }
        }
    }
}

static uint32_t st_read(void *user, void *in, int player)
{
    Layer *l = in;
    uint32_t v = 0;
    int i;

    (void)user;
    for (i = 0; i < l->n; i++) {
        const Dev *d = &l->dev[i];
        int b;

        if (d->player != player) {
            continue;
        }
        if (d->gp) {
            static const struct {
                SDL_GamepadButton b;
                uint32_t bit;
            } BTN[] = { { SDL_GAMEPAD_BUTTON_SOUTH, 1 }, { SDL_GAMEPAD_BUTTON_EAST, 2 }, { SDL_GAMEPAD_BUTTON_WEST, 4 },
                        { SDL_GAMEPAD_BUTTON_NORTH, 8 }, { SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, 0x10 },
                        { SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER, 0x20 }, { SDL_GAMEPAD_BUTTON_BACK, 0x100 },
                        { SDL_GAMEPAD_BUTTON_START, 0x200 }, { SDL_GAMEPAD_BUTTON_DPAD_UP, 0x400 },
                        { SDL_GAMEPAD_BUTTON_DPAD_RIGHT, 0x800 }, { SDL_GAMEPAD_BUTTON_DPAD_DOWN, 0x1000 },
                        { SDL_GAMEPAD_BUTTON_DPAD_LEFT, 0x2000 } };

            for (b = 0; b < (int)(sizeof(BTN) / sizeof(BTN[0])); b++) {
                if (SDL_GetGamepadButton(d->gp, BTN[b].b)) {
                    v |= BTN[b].bit;
                }
            }
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_LEFT_TRIGGER) > 8192 ? 0x40 : 0;
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) > 8192 ? 0x80 : 0;
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_LEFTY) < -16384 ? 0x400 : 0;
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_LEFTX) > 16384 ? 0x800 : 0;
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_LEFTY) > 16384 ? 0x1000 : 0;
            v |= SDL_GetGamepadAxis(d->gp, SDL_GAMEPAD_AXIS_LEFTX) < -16384 ? 0x2000 : 0;
        } else {
            static const uint32_t JB[10] = { 4, 1, 2, 8, 0x10, 0x20, 0x40, 0x80, 0x100, 0x200 };
            Uint8 h = SDL_GetJoystickHat(d->joy, 0);

            for (b = 0; b < 10; b++) {
                v |= SDL_GetJoystickButton(d->joy, b) ? JB[b] : 0;
            }
            v |= (h & SDL_HAT_UP ? 0x400 : 0) | (h & SDL_HAT_RIGHT ? 0x800 : 0) | (h & SDL_HAT_DOWN ? 0x1000 : 0) |
                 (h & SDL_HAT_LEFT ? 0x2000 : 0);
            v |= SDL_GetJoystickAxis(d->joy, 1) < -16384 ? 0x400 : 0;
            v |= SDL_GetJoystickAxis(d->joy, 0) > 16384 ? 0x800 : 0;
            v |= SDL_GetJoystickAxis(d->joy, 1) > 16384 ? 0x1000 : 0;
            v |= SDL_GetJoystickAxis(d->joy, 0) < -16384 ? 0x2000 : 0;
        }
    }
    return v;
}

/* ------------------------------------------------------------------ every control a virtual controller has, read from SDL */

static void refresh(void)
{
    SDL_UpdateJoysticks();
    SDL_UpdateGamepads();
}

static void check_gamepad(PihRun *run, const PihProfile *p, PihDevice *d)
{
    static const uint8_t EDGE[4] = { 0, 128, 255, 129 };
    static const Sint16 WANT[4] = { -32768, 0, 32767, 258 };
    SDL_Gamepad *gp = SDL_OpenGamepad(pih_id(d));
    char why[160] = "";
    int i, k, ok = gp != NULL;

    for (i = 0; ok && i < SDL_GAMEPAD_BUTTON_COUNT; i++) {
        for (k = 1; ok && k >= 0; k--) {
            SDL_SetJoystickVirtualButton(pih_joystick(d), i, k);
            refresh();
            if (SDL_GetGamepadButton(gp, (SDL_GamepadButton)i) != (k != 0)) {
                SDL_snprintf(why, sizeof(why), "button %d reads %d", i, !k);
                ok = 0;
            }
        }
    }
    pih_check(run, p, "SDL reads every gamepad button", ok, "%s", why);

    for (i = 0; ok && i < 4; i++) {
        const uint8_t other = EDGE[(i + 1) % 4];

        for (k = 0; k < 2; k++) {
            const SDL_GamepadAxis x = k ? SDL_GAMEPAD_AXIS_RIGHTX : SDL_GAMEPAD_AXIS_LEFTX;

            pih_stick(d, k, EDGE[i], other);
            refresh();
            if (SDL_GetGamepadAxis(gp, x) != WANT[i] || SDL_GetGamepadAxis(gp, (SDL_GamepadAxis)(x + 1)) != WANT[(i + 1) % 4]) {
                SDL_snprintf(why, sizeof(why), "stick %d at %d,%d reads %d,%d", k, EDGE[i], other, SDL_GetGamepadAxis(gp, x),
                             SDL_GetGamepadAxis(gp, (SDL_GamepadAxis)(x + 1)));
                ok = 0;
            }
            pih_stick(d, k, 128, 128);
        }
    }
    pih_check(run, p, "SDL reads both sticks from end to end", ok, "%s", why);

    for (i = 0; ok && i < 2; i++) {
        const SDL_GamepadAxis axis = i ? SDL_GAMEPAD_AXIS_RIGHT_TRIGGER : SDL_GAMEPAD_AXIS_LEFT_TRIGGER;
        Sint16 half;

        pih_trigger(d, i, 128);
        refresh();
        half = SDL_GetGamepadAxis(gp, axis);
        pih_trigger(d, i, 255);
        refresh();
        ok = half > 16000 && half < 17000 && SDL_GetGamepadAxis(gp, axis) == 32767;
        pih_trigger(d, i, 0);
        refresh();
        ok = ok && SDL_GetGamepadAxis(gp, axis) == 0;
        if (!ok) {
            SDL_snprintf(why, sizeof(why), "trigger %d: half reads %d, released %d", i, half, SDL_GetGamepadAxis(gp, axis));
        }
    }
    pih_check(run, p, "SDL reads both triggers released, half and full", ok, "%s", why);

    for (i = 0; ok && i < p->ntouchpads; i++) {
        for (k = 0; ok && k < p->fingers[i]; k++) {
            bool down = false;
            float x = 0, y = 0;

            ok = pih_touch(d, i, k, 1, 1.0f, 0.25f);
            refresh();
            ok = ok && SDL_GetGamepadTouchpadFinger(gp, i, k, &down, &x, &y, NULL) && down && x == 1.0f && y == 0.25f;
            pih_touch(d, i, k, 0, 1.0f, 0.25f);
            refresh();
            ok = ok && SDL_GetGamepadTouchpadFinger(gp, i, k, &down, NULL, NULL, NULL) && !down;
        }
        ok = ok && !pih_touch(d, i, p->fingers[i], 1, 0, 0);
    }
    pih_check(run, p, "SDL reads every finger on every touchpad", ok, "touchpad %d of %d", i, p->ntouchpads);

    for (i = 0; ok && i < p->nsensors; i++) {
        float v[3] = { 0, 0, 0 };

        SDL_SetGamepadSensorEnabled(gp, p->sensors[i], true);
        ok = pih_sensor(d, p->sensors[i], -1.5f, 9.75f, 0.5f);
        refresh();
        ok = ok && SDL_GetGamepadSensorData(gp, p->sensors[i], v, 3) && v[0] == -1.5f && v[1] == 9.75f && v[2] == 0.5f;
    }
    pih_check(run, p, "SDL reads every motion sensor", ok, "sensor %d of %d", i, p->nsensors);
    SDL_CloseGamepad(gp);
}

static void check_joystick(PihRun *run, const PihProfile *p, PihDevice *d)
{
    SDL_Joystick *j = pih_joystick(d);
    int i, ok = 1;

    for (i = 0; ok && i < p->naxes; i++) {
        pih_raw_axis(d, i, -32768);
        refresh();
        ok = SDL_GetJoystickAxis(j, i) == -32768;
        pih_raw_axis(d, i, 32767);
        refresh();
        ok = ok && SDL_GetJoystickAxis(j, i) == 32767;
        pih_raw_axis(d, i, 0);
    }
    for (i = 0; ok && i < p->nbuttons; i++) {
        SDL_SetJoystickVirtualButton(j, i, true);
        refresh();
        ok = SDL_GetJoystickButton(j, i);
        SDL_SetJoystickVirtualButton(j, i, false);
    }
    pih_check(run, p, "SDL reads every axis and button", ok, "stopped at %d", i);
    pih_check(run, p, "a joystick refuses what it lacks",
              !pih_trigger(d, 0, 9) && !pih_touch(d, 0, 0, 1, 0, 0) && !pih_sensor(d, SDL_SENSOR_GYRO, 0, 0, 0), "it took it");
}

static void every_control(PihRun *run, const PihProfile *p, void *user)
{
    static const char SCRIPT[] = "plug 7 %s\nwait 1\ntrigger 7 right 255\nstick 7 right 255 0\ntouch 7 1 0.5 1\n"
                                 "gyro 7 1 2 -3\naccel 7 0 9.5 0\nwait 1\ntouch 7 1 up\ntrigger 7 right 0\nend\n";
    PihDevice *d = pih_attach(p);
    char text[sizeof(SCRIPT) + 32], err[200] = "";
    PihScript *s;

    (void)user;
    if (!d) {
        pih_check(run, p, "attaches with all its controls", 0, "%s", SDL_GetError());
        return;
    }
    if (p->gamepad) {
        check_gamepad(run, p, d);
    } else {
        check_joystick(run, p, d);
    }
    pih_detach(d);
    pih_run_pump(run);

    SDL_snprintf(text, sizeof(text), SCRIPT, p->name);
    s = pih_script_parse(text, "controls", err, sizeof(err));
    if (s && p->ntouchpads && p->fingers[0] > 1) {
        PihProfiles *all = pih_profiles_load(pih_run_profiles_dir(run), err, sizeof(err));
        PihRig *rig = pih_rig_new(all);
        SDL_Gamepad *gp;
        float v[3] = { 0, 0, 0 }, y = 0;
        bool down = false;
        int ok;

        pih_script_frame(s, rig);
        gp = SDL_OpenGamepad(pih_id(pih_rig_slot(rig, 7)));
        SDL_SetGamepadSensorEnabled(gp, SDL_SENSOR_GYRO, true);
        pih_script_frame(s, rig);
        refresh();
        SDL_GetGamepadTouchpadFinger(gp, 0, 1, &down, NULL, &y, NULL);
        SDL_GetGamepadSensorData(gp, SDL_SENSOR_GYRO, v, 3);
        ok = SDL_GetGamepadAxis(gp, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) == 32767 && down && y == 1.0f && v[2] == -3.0f &&
             SDL_GetGamepadAxis(gp, SDL_GAMEPAD_AXIS_RIGHTX) == 32767 &&
             SDL_GetGamepadAxis(gp, SDL_GAMEPAD_AXIS_RIGHTY) == -32768;
        pih_script_frame(s, rig);
        refresh();
        SDL_GetGamepadTouchpadFinger(gp, 0, 1, &down, NULL, NULL, NULL);
        ok = ok && !down && SDL_GetGamepadAxis(gp, SDL_GAMEPAD_AXIS_RIGHT_TRIGGER) == 0;
        pih_check(run, p, "a script moves the trigger, right stick, touchpad and gyro", ok, "%s", err);
        SDL_CloseGamepad(gp);
        pih_rig_free(rig);
        pih_profiles_free(all);
        pih_run_pump(run);
    }
    pih_check(run, p, "a script line for each control is read", s != NULL, "%s", err);
    pih_script_free(s);
    s = pih_script_parse("press 8 south\n", "slots", err, sizeof(err));
    pih_check(run, p, "a slot past the last one is refused", s == NULL, "it was read");
    pih_script_free(s);
}

int main(int argc, char **argv)
{
    PihAdapter a;

    memset(&a, 0, sizeof(a));
    a.name = "pih-selftest";
    a.open = st_open;
    a.close = st_close;
    a.pump = st_pump;
    a.read = st_read;
    a.players = 2;
    a.third_shares_first = 1;
    a.extra = every_control;
    return pih_main(&a, argc, argv);
}
