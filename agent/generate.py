"""Еженедельный запуск: готовит контент на неделю и присылает на проверку.
Запуск: python -m agent.generate"""
import sys

from . import content, state as st, telegram


def main():
    state = st.load()
    try:
        content.generate_week(state)
    except Exception as e:
        telegram.send_text(f"⚠️ Не получилось подготовить контент: {e}")
        st.save(state)
        sys.exit(1)
    st.save(state)


if __name__ == "__main__":
    main()
