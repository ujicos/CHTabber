"""Denser equivalent-meter beat lines without quantizing musical attacks."""
from collections import defaultdict
import math
import re

from .model import RESOLUTION


def dense_beat_grid(chart, song, notes):
    origin = song.measure_ticks[0] if song.measure_ticks else 0
    divisor = RESOLUTION
    for tick, _, _ in notes:
        if tick >= origin:
            divisor = math.gcd(divisor, tick-origin)
    factor = RESOLUTION // max(1,divisor)
    limited = factor > 16
    if limited:
        factor = 16
    power = factor & -factor
    odd = factor // power
    # Move the first real measure to a complete bar boundary, compensating only
    # the silent pre-roll tempo. This fixes off-grid video-pre-roll tick phases.
    anchor = max(RESOLUTION*4,round(origin/(RESOLUTION*4))*RESOLUTION*4) if origin else 0
    first_time = song.seconds_at(origin)
    def mapped(tick):
        if tick >= origin:
            return (tick+anchor-origin)*odd
        return round(song.seconds_at(tick)/first_time*anchor)*odd if first_time else tick*odd
    blocks = re.split(r'(?=^\[)',chart,flags=re.MULTILINE)
    rendered = []
    event_pattern = re.compile(r'^\s*(\d+) = (.*)$')
    for block in blocks:
        if not block.strip():
            continue
        lines = block.splitlines()
        name = lines[0].strip()
        if name == '[Song]':
            rendered.append('\n'.join(lines))
            continue
        events = []
        for line in lines[1:]:
            match = event_pattern.match(line)
            if match:
                events.append((int(match.group(1)),match.group(2)))
        if name == '[SyncTrack]':
            adjusted = []
            if origin:
                adjusted.append((0,1,f'B {round(anchor/RESOLUTION*60_000/first_time*odd)}'))
                adjusted.append((0,0,f'TS {4*odd*power} {2+int(math.log2(power))}'))
            for tick,event in events:
                if tick < origin:
                    continue
                if event.startswith('B '):
                    value = 'B '+str(int(event[2:])*odd)
                    adjusted.append((mapped(tick),1,value))
                elif event.startswith('TS '):
                    values = event.split()
                    numerator = int(values[1])*odd*power
                    exponent = (int(values[2]) if len(values)>2 else 2)+int(math.log2(power))
                    adjusted.append((mapped(tick),0,f'TS {numerator} {exponent}'))
                else:
                    adjusted.append((mapped(tick),2,event))
            output = [(tick,event) for tick,_,event in sorted(set(adjusted))]
        else:
            groups = defaultdict(list)
            for tick,event in events:
                if event.startswith('N '):
                    _,lane,length=event.split()
                    groups[tick].append((int(lane),int(length)))
            toggle = set()
            previous_tick,previous_lanes = None,None
            for tick,chord in sorted(groups.items()):
                lanes = tuple(sorted(lane for lane,_ in chord if lane in (0,1,2,3,4,7)))
                if not lanes:
                    continue
                if previous_tick is not None and len(lanes)==1 and lanes!=previous_lanes and not any(lane==6 for lane,_ in chord):
                    old_natural = tick-previous_tick <= RESOLUTION*65//192
                    new_natural = mapped(tick)-mapped(previous_tick) <= RESOLUTION*65//192
                    if old_natural != new_natural:
                        toggle.add(tick)
                previous_tick,previous_lanes=tick,lanes
            output=[]
            old_forced={tick for tick,chord in groups.items() if any(lane==5 for lane,_ in chord)}
            for tick,event in events:
                if event.startswith('N '):
                    _,lane,length=event.split()
                    if int(lane)==5 and tick in toggle:
                        continue
                    event=f'N {lane} {mapped(tick+int(length))-mapped(tick)}'
                output.append((mapped(tick),event))
            output.extend((mapped(tick),'N 5 0') for tick in toggle if tick not in old_forced)
            output.sort(key=lambda item:item[0])
        rendered.append(name+'\n{\n'+''.join(f'  {tick} = {event}\n' for tick,event in output)+'}\n')
    return '\n'.join(rendered), {'subdivisions_per_quarter':factor,'tempo_multiplier':odd,
                                'meter_multiplier':power,'original_grid_origin':origin,
                                'aligned_grid_origin':anchor*odd,'limited_density':limited}
