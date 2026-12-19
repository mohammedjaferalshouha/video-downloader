"""Headless backend entrypoint launched by run_gui.py."""

from startup_metrics import configure as configure_startup_metrics, mark as mark_startup

configure_startup_metrics(process="backend")
mark_startup("backend_script_enter")

from app_controller import AppController
mark_startup("backend_imports_complete")


def main():
    mark_startup("controller_init_begin")
    controller = AppController()
    mark_startup("controller_init_complete")
    controller.run()


if __name__ == "__main__":
    main()
