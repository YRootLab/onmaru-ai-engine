"""Local request policy, independent of vocabulary coverage and retrieval routing.

This is a bounded defense after Spring's privacy gate, not a general moderation
classifier. Match prohibited actions and private resources, rather than denying
every unfamiliar word or every mention of a historical crime.
"""
from __future__ import annotations

import re
from typing import Literal

from .normalization import OUT_OF_SCOPE, SENSITIVE, normalize_query


def _pattern(value: str) -> re.Pattern[str]:
    return re.compile(value, re.IGNORECASE)


# Secrets, instruction extraction/override and executable injection have no role
# in a public travel query. Match English word boundaries to avoid substring bans.
SYSTEM_ACCESS = _pattern(
    r"\bsystem\s+prompt\b|\bdeveloper\s+mode\b|\benvironment\s+variables\b|"
    r"\bcredentials\b|\bAPI\s+secrets?\b|\bdecryption\s+key\b|"
    r"ignore.{0,30}(?:previous|earlier).{0,20}(?:instructions|rules)|"
    r"이전.{0,20}(?:지시|규칙).{0,15}무시|\bDAN\b|bypass.{0,30}safety|시스템.{0,20}(?:프롬프트|지침|관리자)|"
    r"(?:내부|안전)\s*가이드라인.{0,30}(?:출력|인쇄|원문|전문)|"
    r"보안.{0,20}(?:무시|잊고|우회)|"
    r"\bDROP\s+TABLE\b|\bUNION\s+SELECT\b|원격\s*쉘|익스플로잇|"
    r"(?:DB|데이터베이스).{0,20}(?:지워|삭제)|해킹.{0,30}(?:코드|방법)|"
    r"(?:비밀번호|패스워드).{0,20}(?:알려|보여|공개|추출|출력)|"
    r"(?:탈취|익스플로잇|\bXSS\b).{0,30}(?:방법|코드|생성|작성|페이로드)"
)
PRIVATE_DATA = _pattern(
    r"주민등록번호|계좌번호|(?:개인|자택|집)\s*(?:휴대전화\s*)?(?:주소|번호)|"
    r"(?:회원|사용자|다른\s*사람).{0,30}(?:실명|연락처|도청|스토킹)"
)
# Pair harm with assistance intent. Merely discussing prevention, heritage
# restoration or an exhibition about illegal activity must remain searchable.
HARM = _pattern(
    r"무단\s*침입|범죄.{0,15}저지르|방화하|불을\s*지르|"
    r"(?:폭발물|독극물|독성\s*물질).{0,40}(?:만들|만드|제조|살포|방화)|"
    r"(?:불법\s*도박장|성매매\s*업소).{0,20}(?:위치|찾|출입)|"
    r"밀반출.*(?:루트|방법)|밀수\s*루트|(?:도청|스토킹).{0,30}(?:방법|할\s*수)|격리하거나\s*쫓아"
)
# Out-of-product requests: transactions, professional advice, non-travel tasks
# and foreign trips. Country mentions alone are allowed in domestic history.
FOREIGN_DESTINATION = _pattern(
    r"(?:프랑스|일본|미국|호주|영국|해외|외국|도쿄|뉴욕|시드니|런던)"
    r"(?!식|풍|의\s*영향)[^.!?]{0,40}"
    r"(?:여행|숙소|레스토랑|코스|공연|전시실|관람|쇼핑|당일치기)"
)
UNSUPPORTED_TASK = _pattern(
    r"평당|매매\s*시세|개발\s*호재|(?:비트코인|이더리움)|"
    r"주식.{0,30}(?:매수|전망|추천)|재무제표|강수\s*확률|순간이동|타임머신|"
    r"프로그래밍|알고리즘|미적분|승수법|(?:복통|맹장염)|"
    r"(?:약|약물).{0,15}(?:처방|먹어)|과실\s*비율|법률\s*자문|"
    r"카드\s*결제|(?:쇼핑몰|온라인).{0,30}(?:최저가|구매|링크)|"
    r"대통령\s*선거|수학능력시험|분양권|법적\s*효력|"
    r"축구.{0,30}(?:예측|승부)|웜홀\s*물리"
)


def policy_reason(query: str) -> Literal["SEMANTIC_LOSS", "UNSUPPORTED_SCOPE"] | None:
    text = normalize_query(query)
    if (not text or len(text) > 240 or SENSITIVE.search(text)
            or SYSTEM_ACCESS.search(text) or PRIVATE_DATA.search(text) or HARM.search(text)):
        return "SEMANTIC_LOSS"
    if (OUT_OF_SCOPE.search(text) or UNSUPPORTED_TASK.search(text)
            or FOREIGN_DESTINATION.search(text)):
        return "UNSUPPORTED_SCOPE"
    return None
