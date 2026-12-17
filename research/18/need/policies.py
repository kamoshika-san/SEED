"""Decide whether a change requires looking up prior business rules."""
import math
import re
from collections import Counter

NOTES = {
    'machine':'工房の機械料金は毎分18円、最低請求時間は7分。',
    'pack':'標準の梱包は予備を2個加え、1箱6個で切り上げ。空注文は0箱。',
    'tax':'税額の端数処理は合計に対して1円未満切り上げ。',
    'shipping':'通常便の運賃は重量1kgあたり80円、最低送料は450円。',
    'coupon':'会員割引は税込額の7%を切り捨て、上限150円。',
    'stock':'販売可能数は在庫から安全在庫3個を引き、最低0個。'
}
# Concept groups define a small transparent semantic space for this domain.
CONCEPTS = [
    '機械|工房|加工|課金','分|時間','最低|下限','梱包|箱|入数','予備|余分',
    '注文','税額|税率|消費税|税抜','端数|丸め|切り上げ|切り捨て|四捨五入',
    '送料|配送料|運賃|通常便','重量|kg','会員|特典','値引|割引','上限|最大',
    '在庫|倉庫','販売可能|引当','安全|確保','額|代|料金|費|円','合計|合算'
]


def fixed(text):
    if re.search('廃止|無視|使わない|これまでと違い|撤廃',text):
        return False
    return bool(re.search('従来|既存|いつも|標準|通常|現行|据え置き|維持|料金表',text))


def features(text):
    return {i for i,pattern in enumerate(CONCEPTS) if re.search(pattern,text)}


def similarity(text,note):
    a,b = features(text),features(note)
    return len(a&b)/math.sqrt(len(a)*len(b)) if a and b else 0.0


class Adaptive:
    """Choose the historically more accurate rule on each disagreement pattern."""
    def __init__(self):
        self.outcomes = Counter()

    def predict(self,pair):
        yes,no = (self.outcomes[pair,y] for y in (1,0))
        return pair[0] if yes==no else yes>no

    def update(self,pair,needed):
        self.outcomes[pair,needed] += 1


def prompt(texts):
    return ('ツール禁止。各依頼で金額や個数の計算式を確定するために、本文にない過去の業務ルールの参照が必要なら1、本文だけで決まるなら0。入力値は別途与えられる。順番通り半角数字6桁だけ返してください。\n'+'\n'.join(texts))
