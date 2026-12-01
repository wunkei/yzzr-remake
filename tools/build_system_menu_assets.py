"""Export Play_Interface.file_mc, GameStop and Panel_key_v1 at source coordinates."""
from pathlib import Path
import hashlib
import json
import struct
import subprocess
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_hud_and_bag_assets import decompress_swf, swf_tag_stream, iter_swf_tags
from tools.build_player_fixed_frames import _pack_tag, _tag_start
from tools.build_sel_map_assets import find_ffdec, parse_place, parse_svg_origin, get_sprite_frames
from tools.build_stage1_stage2_assets import parse_swf_dictionary
from tools.build_town_ui_assets import source_placements

BUILD = ROOT / '.build/system_menu'
OUTPUT = ROOT / 'python_assets/system_menu'
MAIN = ROOT / '(SWF Data)/scripts/_assets/assets.swf'
KEYS = ROOT / 'yzzr_all_swf/Panel_key_v1.swf'


def strip_children(source, symbol, predicate, target):
    raw = decompress_swf(source)
    chunks = []
    for code, payload in swf_tag_stream(raw):
        if code == 39 and struct.unpack_from('<H', payload)[0] == symbol:
            tags = []
            for tag, data in iter_swf_tags(payload[4:]):
                if tag in (26,70) and predicate(parse_place(tag,data)):
                    continue
                tags.append(_pack_tag(tag,data))
            payload = payload[:4] + b''.join(tags)
        chunks.append(_pack_tag(code,payload))
    result = raw[:_tag_start(raw)] + b''.join(chunks)
    result = result[:4] + struct.pack('<I',len(result)) + result[8:]
    target.write_bytes(result)


def export(source, symbols, name):
    for ext in ('png','svg'):
        folder = BUILD / name / ext
        folder.mkdir(parents=True,exist_ok=True)
        subprocess.run([str(find_ffdec()),'-format',f'sprite:{ext},button:{ext}',
                        '-selectid',','.join(map(str,symbols)),'-export','sprite,button',
                        str(folder),str(source)],check=True,capture_output=True)


def save_frame(export_name, kind, cid, stem, dest, position=(0,0), scale=1):
    root = BUILD / export_name
    png = next(p for p in (root/'png'/kind).iterdir() if p.name.split('_')[1] == str(cid)) / f'{stem}.png'
    svg = next(p for p in (root/'svg'/kind).iterdir() if p.name.split('_')[1] == str(cid)) / f'{stem}.svg'
    im = Image.open(png).convert('RGBA')
    origin = parse_svg_origin(svg,im.size)
    bounds = im.getbbox() or (0,0,*im.size)
    im = im.crop(bounds)
    if scale != 1:
        im = im.resize((round(im.width*scale),round(im.height*scale)),Image.Resampling.LANCZOS)
    path = OUTPUT / dest
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path)
    return {'image':dest, 'rect':[round(position[0]+(bounds[0]-origin[0])*scale,4),
                                 round(position[1]+(bounds[1]-origin[1])*scale,4),*im.size]}


def build():
    BUILD.mkdir(parents=True,exist_ok=True)
    roots,_=source_placements()
    source_sprites,*_=parse_swf_dictionary(MAIN)
    menu_children=get_sprite_frames(source_sprites[388][1])[1]
    menu_position=roots['file_mc']['mat'][4:]
    stripped=BUILD/'menu_background.swf'
    strip_children(MAIN,388,lambda p: bool(p['name']),stripped)
    export(stripped,[388],'menu_bg')
    export(MAIN,[366,371,376,381,387,4233],'menu')
    result={'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (MAIN,KEYS)},
            'menu':{'background':save_frame('menu_bg','sprites',388,'1','menu.png',menu_position),'buttons':{}},
            'pause':save_frame('menu','sprites',4233,'1','pause.png')}
    for child in menu_children.values():
        name=child['name']
        if name not in ('A','C','key_mc','save_mc','city_mc','gameStop_btn'):continue
        x,y=child['mat'][4:]
        pos=(menu_position[0]+x,menu_position[1]+y)
        states=({'selected':'1','up':'2','hover':'2','down':'1','hit':'2'} if name in ('A','C') else
                {'up':'1_up','hover':'2_over','down':'3_down','hit':'4_hittest'})
        result['menu']['buttons'][name]={'source_id':child['cid'],'states':{
            state:save_frame('menu','sprites' if name in ('A','C') else 'buttons',child['cid'],stem,
                             f'menu/{name}_{state}.png',pos,child['mat'][0])
            for state,stem in states.items()}}
    time=next(c for c in menu_children.values() if c['name']=='time_txt')
    result['menu']['time_position']=[menu_position[i]+time['mat'][4+i] for i in range(2)]
    key_sprites,*_=parse_swf_dictionary(KEYS)
    key_children=get_sprite_frames(key_sprites[150][1])[1]
    stripped=BUILD/'keys_background.swf'
    strip_children(KEYS,150,lambda p:p['cid'] in (89,10,96,104,112,121,149),stripped)
    export(stripped,[150],'keys_bg')
    export(KEYS,[89,19,10,96,104,121,149,133,140,148],'keys')
    result['keys']={'background':save_frame('keys_bg','sprites',150,'1','keys.png'),'buttons':{},'slots':{},'frames':{}}
    for child in key_children.values():
        cid=child['cid'];name=child['name'];pos=child['mat'][4:]
        if cid==89:
            result['keys']['slots'][name]=list(pos)
        if cid in (10,96,104,121):
            name={10:'reset',96:'confirm',104:'player1',121:'close'}[cid]
            result['keys']['buttons'][name]={'source_id':cid,'states':{
                state:save_frame('keys','sprites',cid,stem,f'keys/{name}_{state}.png',pos)
                for state,stem in {'up':'1','hover':'2','down':'3','hit':'1'}.items()}}
    # Export the actual key timeline and labels, rather than typesetting keycaps.
    frame=1;labels={}
    for code,data in iter_swf_tags(key_sprites[89][1]):
        if code==43: labels[data.split(b'\0')[0].decode('utf8')]=frame
        elif code==1: frame+=1
    result['keys']['labels']=labels
    for label,frame in labels.items():
        result['keys']['frames'][label]=save_frame('keys','sprites',89,str(frame),f'keys/key_{label}.png')
    result['keys']['selection']={state:save_frame('keys','sprites',19,frame,f'keys/selection_{state}.png',(-2.65,2.85))
                                 for state,frame in {'hover':'2','selected':'3'}.items()}
    warning_pos = next(c['mat'][4:] for c in key_children.values() if c['cid'] == 149)
    result['keys']['warning'] = {
        'background': save_frame('keys','sprites',149,'1','keys/warning.png',warning_pos),
        'buttons': {},
    }
    for child in get_sprite_frames(key_sprites[149][1])[1].values():
        if child['cid'] not in (133,140,148):
            continue
        name = {140:'warning_ok',133:'warning_cancel',148:'warning_close'}[child['cid']]
        pos = tuple(warning_pos[i] + child['mat'][4+i] for i in range(2))
        states = ({'up':'1_up','hover':'2_over','down':'3_down','hit':'4_hittest'} if child['cid']==148
                  else {'up':'1','hover':'2','down':'3','hit':'1'})
        result['keys']['warning']['buttons'][name] = {'states': {
            state: save_frame('keys','buttons' if child['cid']==148 else 'sprites',child['cid'],frame,f'keys/{name}_{state}.png',pos)
            for state, frame in states.items()
        }}
    (OUTPUT/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Exported original system menu, pause overlay, and key settings')


if __name__=='__main__':build()
