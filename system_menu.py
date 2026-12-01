"""Source file_mc menu, GameStop overlay and single-player SetKeyPanel."""
from __future__ import annotations

import json
from pathlib import Path

import pygame

from hidpi import get_scaled_cjk_font, scale_rect, scale_surface_cached
from ui_hitbox import ContentHitbox

ASSET_DIR = Path(__file__).resolve().parent / 'python_assets/system_menu'
DEFAULT_KEYS = (pygame.K_w,pygame.K_s,pygame.K_a,pygame.K_d,pygame.K_j,pygame.K_k,
                pygame.K_l,pygame.K_h,pygame.K_u,pygame.K_i,pygame.K_o,
                pygame.K_1,pygame.K_2,pygame.K_3,pygame.K_SPACE,pygame.K_n)
AS3_SPECIAL = {pygame.K_LEFT:37,pygame.K_UP:38,pygame.K_RIGHT:39,pygame.K_DOWN:40,
               pygame.K_PAGEDOWN:34,
               pygame.K_SEMICOLON:186,pygame.K_EQUALS:187,pygame.K_COMMA:188,
               pygame.K_MINUS:189,pygame.K_PERIOD:190,pygame.K_SLASH:191,
               pygame.K_BACKQUOTE:192,pygame.K_LEFTBRACKET:219,pygame.K_BACKSLASH:220,
               pygame.K_RIGHTBRACKET:221,pygame.K_QUOTE:222}
AS3_SPECIAL.update({getattr(pygame,f'K_KP{i}'):96+i for i in range(10)})
AS3_SPECIAL.update({pygame.K_KP_PLUS:107,pygame.K_KP_MINUS:109,pygame.K_KP_DIVIDE:111,
                    pygame.K_KP_MULTIPLY:106,pygame.K_KP_PERIOD:110})


def source_key_code(key):
    if key is None:return -1
    if pygame.K_a <= key <= pygame.K_z:return key-32
    if pygame.K_0 <= key <= pygame.K_9 or key==pygame.K_SPACE:return key
    return AS3_SPECIAL.get(key,-1)


class BoundKeys:
    def __init__(self, raw, bindings):self.raw,self.bindings=raw,bindings
    def __getitem__(self,key):
        if key in DEFAULT_KEYS:
            physical=self.bindings[DEFAULT_KEYS.index(key)]
            return physical is not None and bool(self.raw[physical])
        if key in self.bindings:
            return False
        return bool(self.raw[key])


class OriginalSystemMenu:
    def __init__(self):
        self.manifest=json.loads((ASSET_DIR/'manifest.json').read_text('utf8'))
        self.images={}
        self.is_open=False
        self.key_panel_open=False
        self.quality='high'
        self.save_cooldown=0.0
        self.bindings=list(DEFAULT_KEYS)
        self.draft=list(self.bindings)
        self.selected_key=None
        self.warning_open=False
        self.notice=''
        self.notice_timer=0.0
        self.pressed=None
        self.entered=False
        self.hitboxes={}
        self._menu_bounds=pygame.Rect(self.manifest['menu']['background']['rect'])
        self._controls={name:self._hit(info['states']['hit'],name)
                        for name,info in self.manifest['menu']['buttons'].items()}
        self._key_controls={name:self._hit(info['states']['hit'],name)
                            for name,info in self.manifest['keys']['buttons'].items() if name!='player1'}
        self._warning_controls={name:self._hit(info['states']['hit'],name)
                                for name,info in self.manifest['keys']['warning']['buttons'].items()}
        # key_mast is the original full keycap hit area, not just its letter.
        for name,pos in self.manifest['keys']['slots'].items():
            info=self.manifest['keys']['frames']['k0']
            self._key_controls[name]=self._hit(info,name,pos)

    def image(self,path):
        if path not in self.images:
            surface=pygame.image.load(str(ASSET_DIR/path))
            self.images[path]=surface.convert_alpha() if pygame.display.get_surface() else surface
        return self.images[path]

    def _hit(self,info,name,offset=(0,0)):
        x,y,w,h=info['rect']
        return ContentHitbox.from_surface(self.image(info['image']),
                                         (round(x+offset[0]),round(y+offset[1])),min_alpha=1,tag=name)

    def blit(self,surface,info,scale,offset=(0,0)):
        x,y,w,h=info['rect']
        rect=scale_rect((x+offset[0],y+offset[1],w,h),scale)
        surface.blit(scale_surface_cached(self.image(info['image']),rect.size),rect)

    def toggle(self):
        self.is_open=not self.is_open
        self.entered=False
        self.pressed=None

    def close(self):
        self.is_open=False
        self.key_panel_open=False
        self.selected_key=None
        self.warning_open=False
        self.pressed=None
        self.hitboxes.clear()

    def update(self,dt):
        self.save_cooldown=max(0,self.save_cooldown-max(0,dt))
        self.notice_timer=max(0,self.notice_timer-max(0,dt))

    def controls(self):
        if self.key_panel_open:
            return self._warning_controls if self.warning_open else self._key_controls
        return self._controls if self.is_open else {}

    def motion(self,pos):
        if self.is_open and not self.key_panel_open:
            inside=pos is not None and self._menu_bounds.collidepoint(pos)
            if self.entered and not inside:self.close()
            elif inside:self.entered=True

    def pointer_down(self,pos):
        controls=self.controls()
        self.pressed=next((name for name,hit in controls.items() if pos is not None and hit.collidepoint(pos)),None)
        if self.pressed=='gameStop_btn':
            self.close()
            return 'pause'
        return None

    def pointer_up(self,pos):
        pressed=self.pressed
        self.pressed=None
        controls=self.controls()
        if pressed is None or pos is None or pressed not in controls or not controls[pressed].collidepoint(pos):return None
        if self.key_panel_open:
            if self.warning_open:
                self.warning_open=False
            elif pressed.startswith('p1_'):
                self.selected_key=int(pressed[3:])
            elif pressed=='close':
                self.key_panel_open=False
                self.selected_key=None
            elif pressed=='reset':
                self.draft=list(DEFAULT_KEYS)
                self.selected_key=None
            elif pressed=='confirm' and None not in self.draft:
                self.bindings=list(self.draft)
                self.key_panel_open=False
                self.selected_key=None
                return 'keys_saved'
            elif pressed=='confirm':
                self.warning_open=True
            return None
        if pressed in ('A','C'):
            self.quality='high' if pressed=='A' else 'low'
            return 'quality'
        if pressed=='key_mc':
            self.is_open=False
            self.key_panel_open=True
            self.draft=list(self.bindings)
            self.selected_key=None
            self.warning_open=False
            return 'keys_opened'
        if pressed=='save_mc':
            if self.save_cooldown>0:return None
            return 'save'
        if pressed=='city_mc':
            self.close()
            return 'town'
        return None

    def handle_key(self,key):
        if not self.key_panel_open:return False
        if self.warning_open:
            if key in (pygame.K_ESCAPE,pygame.K_RETURN):self.warning_open=False
            return True
        if key==pygame.K_ESCAPE:
            self.key_panel_open=False
            self.selected_key=None
            return True
        if self.selected_key is not None:
            index=self.selected_key
            # SetKeyPanel.downHandle unassigns a duplicate key; confirm stays
            # unavailable until every original action has a distinct binding.
            self.draft=[None if existing==key else existing for existing in self.draft]
            self.draft[index]=key if source_key_code(key)>=0 else None
            if self.draft[index] is None:
                self.notice='不支持该键位'
                self.notice_timer=2.0
            self.selected_key=None
        return True

    def map_event_key(self,key):
        if key in self.bindings:return DEFAULT_KEYS[self.bindings.index(key)]
        if key in DEFAULT_KEYS:return None
        return key

    def held_keys(self,raw):return BoundKeys(raw,self.bindings)

    def draw(self,surface,pos,scale=1):
        self.hitboxes.clear()
        if self.key_panel_open:
            data=self.manifest['keys']
            self.blit(surface,data['background'],scale)
            for name,position in data['slots'].items():
                index=int(name[3:])
                code=source_key_code(self.draft[index])
                label='k0' if index==self.selected_key else 'kx' if code<0 else f'k{code}'
                info=data['frames'].get(label,data['frames']['kx'])
                self.blit(surface,info,scale,position)
                state='selected' if index==self.selected_key else 'hover' if pos is not None and self._key_controls[name].collidepoint(pos) else None
                if state:self.blit(surface,data['selection'][state],scale,position)
            buttons=data['buttons'];controls=self._key_controls
        elif self.is_open:
            data=self.manifest['menu']
            self.blit(surface,data['background'],scale)
            buttons=data['buttons'];controls=self._controls
            if self.save_cooldown>0:
                font=get_scaled_cjk_font(12,scale)
                text=font.render(str(int(self.save_cooldown)),True,(255,255,255))
                x,y=data['time_position'];surface.blit(text,(round(x*scale),round(y*scale)))
        else:return
        for name,button in buttons.items():
            hovered=pos is not None and name in controls and controls[name].collidepoint(pos)
            state='down' if hovered and self.pressed==name else 'hover' if hovered else 'up'
            if name in ('A','C') and (name=='A')==(self.quality=='high'):state='selected'
            self.blit(surface,button['states'][state],scale)
        if self.key_panel_open and self.warning_open:
            warning=self.manifest['keys']['warning']
            self.blit(surface,warning['background'],scale)
            controls=self._warning_controls
            for name,button in warning['buttons'].items():
                hovered=pos is not None and controls[name].collidepoint(pos)
                state='down' if hovered and self.pressed==name else 'hover' if hovered else 'up'
                self.blit(surface,button['states'][state],scale)
        if self.key_panel_open and self.notice_timer>0:
            font=get_scaled_cjk_font(22,scale)
            rendered=font.render(self.notice,True,(255,230,140))
            surface.blit(rendered,rendered.get_rect(center=(round(480*scale),round(400*scale))))
        self.hitboxes.update(controls)

    def draw_pause(self,surface,scale=1):
        self.blit(surface,self.manifest['pause'],scale)
