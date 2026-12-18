"""dictado-p49p.5: the pill's Never for <App> button, wired in __main__ (fake controller and watch)."""
import threading

from ecoscribe import __main__ as main


class Ctl:
    def __init__(self, ok=True):
        self.discarded, self.ok, self.threads = [], ok, []

    def discard_meeting(self, d):
        self.discarded.append(d)
        self.threads.append(threading.current_thread())
        return self.ok


class Watch:
    def __init__(self):
        self.never_apps = []

    def never(self, app):
        self.never_apps.append(app)


def test_the_chip_button_discards_the_shown_meeting_and_adds_its_app_off_the_ui_thread():
    ctl, watch, flashes = Ctl(), Watch(), []
    shown = {"dir": "/s/2026-12-18_1400_meeting", "app": "signal"}
    on_never = main.never_action(ctl, watch, lambda msg, s=2.0: flashes.append(msg), shown)
    on_never({"never": "Never for Signal"})
    shown.update(dir=None, app=None)  # the next poll: what the click saw is what counts
    for t in list(threading.enumerate()):
        if t.name == "ecoscribe-never":
            t.join(5)
    assert ctl.discarded == ["/s/2026-12-18_1400_meeting"] and watch.never_apps == ["signal"]
    assert ctl.threads[0] is not threading.main_thread()
    assert flashes == ["Signal won't be recorded again"]
    assert all("\u2014" not in f for f in flashes)


def test_another_meeting_by_then_is_kept_but_the_app_still_joins_the_list():
    ctl, watch, flashes = Ctl(ok=False), Watch(), []
    run = []
    on_never = main.never_action(ctl, watch, lambda msg, s=2.0: flashes.append(msg),
                                 {"dir": "/s/a", "app": "whatsappdesktop"}, start=lambda fn: run.append(fn))
    on_never({})
    assert ctl.discarded == [] and run  # nothing on the UI thread
    run[0]()
    assert ctl.discarded == ["/s/a"] and watch.never_apps == ["whatsappdesktop"]
    assert flashes == ["WhatsApp won't be recorded again"]


def test_no_app_shown_does_nothing():
    ctl, watch, run = Ctl(), Watch(), []
    main.never_action(ctl, watch, lambda *a: None, {"dir": "/s/a", "app": None}, start=run.append)({})
    assert run == [] and ctl.discarded == [] and watch.never_apps == []
