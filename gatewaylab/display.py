from dataclasses import dataclass


@dataclass
class Display:
    """Virtual display selector. Availability changes are supplied by the scenario."""

    auto_return: bool
    selected: str = 'factory'
    donor_ready: bool = False
    factory_menu_visible: bool = False
    factory_menus: int = 0
    blank_ms: int = 0
    last_ms: int = 0
    return_delay_ms: int = 0
    return_at_ms: int | None = None
    returned_at_ms: int | None = None

    @property
    def view(self):
        if self.selected == 'factory':
            return 'Штатное меню' if self.factory_menu_visible else 'Штатный экран'
        return 'Новая мультимедиа' if self.donor_ready else 'Пустой экран'

    def advance(self, at_ms, *, recovering=False):
        deadline = self.return_at_ms
        if deadline is not None and (deadline < at_ms or (deadline == at_ms and not recovering)):
            self.blank_ms += deadline - self.last_ms
            self.last_ms = deadline
            self.return_to_factory()
        if self.selected == 'donor' and not self.donor_ready:
            self.blank_ms += at_ms - self.last_ms
        self.last_ms = at_ms

    def return_to_factory(self):
        self.selected = 'factory'
        self.return_at_ms = None
        self.returned_at_ms = self.last_ms

    def control(self, action):
        if action == 'tick':
            return 'Модельное время продвинулось'
        if action == 'ready':
            self.donor_ready = True
            self.return_at_ms = None
            return 'Новая мультимедиа доступна'
        if action == 'lost':
            self.donor_ready = False
            if self.auto_return and self.selected == 'donor':
                if self.return_delay_ms == 0:
                    self.return_to_factory()
                    return 'Селектор вернул изображение штатной системы'
                if self.return_at_ms is None:
                    self.return_at_ms = self.last_ms + self.return_delay_ms
                return 'Начато ожидание восстановления изображения'
            return 'Новая мультимедиа недоступна'
        if action == 'select_donor' and self.donor_ready:
            self.selected = 'donor'
            return 'Выбран экран новой мультимедиа'
        return 'Новая мультимедиа пока недоступна'

    def on_factory_input(self, event):
        if event.signal == 'menu' and event.value == 'press':
            self.factory_menu_visible = True
            self.factory_menus += 1
            return 'Штатная система открыла своё меню'
        return 'Сообщение осталось в штатной системе'
