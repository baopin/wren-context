import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

_TERMS=re.compile(r"(?:最近|近)\s*([1-9][0-9]{0,2})\s*天|上个月|这个月|上星期|这星期|昨天|今天|前天|上周|本周|这周|上月|本月|去年|今年")

def resolve_calendar(question, timestamp, timezone):
    zone=ZoneInfo(timezone)
    anchor=datetime.fromtimestamp(timestamp,zone)
    day=anchor.date()
    week=day-timedelta(days=day.weekday())
    month=day.replace(day=1)
    next_month=(month+timedelta(days=32)).replace(day=1)
    last_month=(month-timedelta(days=1)).replace(day=1)
    year=day.replace(month=1,day=1)
    delta=timedelta(days=1)
    ranges={
        "前天":(day-2*delta,day-delta),"昨天":(day-delta,day),"今天":(day,day+delta),
        "上周":(week-7*delta,week),"本周":(week,week+7*delta),
        "上月":(last_month,month),"本月":(month,next_month),
        "去年":(year.replace(year=year.year-1),year),"今年":(year,year.replace(year=year.year+1)),
    }
    aliases={"上星期":"上周","这星期":"本周","这周":"本周","上个月":"上月","这个月":"本月"}
    def boundary(value):
        return datetime.combine(value,time.min,tzinfo=zone).isoformat()
    result=[]
    matches={match.group():match.group(1) for match in _TERMS.finditer(question)}
    for term,days in matches.items():
        if days:start,end=day-(int(days)-1)*delta,day+delta
        else:start,end=ranges[aliases.get(term,term)]
        result.append({"term":term,"start_inclusive":boundary(start),"end_exclusive":boundary(end)})
    return anchor.isoformat(),result
