# 9.ai_copywriter.py — ✍️ AI Copywriter (Ads / Shortform / SNS)
# ------------------------------------------------------------
# 실행:
#   streamlit run 9.ai_copywriter.py
# Cloud 배포:
#   1) requirements.txt에 streamlit, google-genai, (선택) python-dotenv 추가
#   2) Streamlit Cloud → Settings → Secrets에 GEMINI_API_KEY 저장
# ------------------------------------------------------------
import os, re, json, html
import streamlit as st

# (선택) 로컬 개발 환경에서만 .env 사용. 설치 안되어도 무시.
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

# =============== LLM (Gemini) ===============
try:
    from google import genai
    from google.genai.types import GenerateContentConfig
except Exception:
    genai = None

# =============== 페이지/환경 설정 ===============
st.set_page_config(page_title="✍️ AI Copywriter", layout="wide")

# =============== 상수/옵션 ===============
SERVICES = [
    "광고 카피 작성",
    "SNS 콘텐츠 작성",
    "15초 숏폼 대본 작성",
    "기사 본문 작성(준비중)",
    "기사 헤드라인 작성(준비중)",
    "블로그 작성(준비중)",
]
TONE_OPTIONS = [
    "😊 친근한","✨ 고급스러운","😏 재치있는","🛋️ 편안한","🧠 전문적인","🚀 대담한","📘 유익한","🎯 설득력 있는","🧱 단호한"
]
VIDEO_TYPES = [
    "제품 시연(효과 증명) Demo","UGC 후기/인증 Testimonial","문제-공감-해결 Skit (PAS)",
    "Before/After 변환","How-to 마이크로 튜토리얼","Listicle 팁(3~5가지)","ASMR/만족 B-roll","언박싱/첫인상(First Impression)",
]
VIDEO_TYPE_GUIDE = {
    "제품 시연(효과 증명) Demo":"- 강한 Hook…\n- USP 1~2개 증명\n- 수치/키워드 자막 + (선택) 소프트 CTA",
    "UGC 후기/인증 Testimonial":"- 1인칭 셀피 톤\n- 문제→사용→결과\n- (선택) 소프트 CTA",
    "문제-공감-해결 Skit (PAS)":"- 문제 제기→공감→해결책\n- 리액션 컷/자막\n- 증거 + (선택) 소프트 CTA",
    "Before/After 변환":"- Before 근접→전환→After\n- 변화 지표 자막\n- (선택) 소프트 CTA",
    "How-to 마이크로 튜토리얼":"- 3~4스텝, 빠른 전개\n- 동사 시작\n- (선택) 요약 + 소프트 CTA",
    "Listicle 팁(3~5가지)":"- 0.5~1초 Hook, 숫자형\n- 팁 단문/예시\n- (선택) 요약 키워드 + 소프트 CTA",
    "ASMR/만족 B-roll":"- 촉감/소리 중심\n- 정보 밀도 유지\n- 3~4단어 자막, (선택) 조용 CTA",
    "언박싱/첫인상(First Impression)":"- 패키지→구성품→핵심3\n- 첫 사용 리액션\n- (선택) 가격/혜택 언급",
}
READY_ONLY = {"기사 본문 작성(준비중)","기사 헤드라인 작성(준비중)","블로그 작성(준비중)"}

# =============== 공통 유틸 ===============
def _get_api_key():
    # 1) Streamlit Cloud Secrets 최우선
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    # 2) 환경변수(.env 포함)
    return os.getenv("GEMINI_API_KEY", "").strip()

def get_api_client():
    api_key = _get_api_key()
    if not api_key:
        st.error("❌ GEMINI_API_KEY가 없습니다. Cloud에서는 Secrets에, 로컬은 .env/환경변수에 키를 넣어주세요.")
        st.stop()
    if genai is None:
        st.error("❌ google-genai 패키지가 없습니다. requirements.txt에 google-genai 추가 후 재배포하세요.")
        st.stop()
    return genai.Client(api_key=api_key)

def _escape_js_text(s:str)->str:
    return json.dumps(s, ensure_ascii=False)

def _dedupe_order(seq):
    seen=set(); out=[]
    for x in seq:
        if x and x not in seen:
            seen.add(x); out.append(x)
    return out

def extract_and_merge_hashtags(body:str, hashtags_field:str):
    body = body or ""; hashtags_field = hashtags_field or ""
    tokens_in_body = re.findall(r'#\S+', body)
    body_clean = re.sub(r'(\s*#\S+)+\s*$', '', body).strip()
    tokens_field = re.findall(r'#\S+', hashtags_field)
    if not tokens_field and hashtags_field.strip():
        tokens_field = [t if t.startswith('#') else f'#{t}' for t in hashtags_field.split()]
    merged = _dedupe_order(tokens_in_body + tokens_field)
    tag_line = " ".join(merged) if merged else ""
    return body_clean, tag_line

# =============== LLM 프롬프트 & 호출 ===============
def build_prompt_ads(params, n_variants, refine_from=None, tweak=""):
    purpose=params["purpose"]; brand=params["brand"]; info_text=params["info_text"]
    keywords=params["keywords"]; tone=params["tone"]; lang=params["lang"]; length=params["length"]
    product_name=params.get("product_name","")
    if purpose=="브랜딩":
        purpose_rule="브랜딩 캠페인… 제품 직접 홍보 금지, 브랜드 이미지 강화."
        info_label="브랜드 정보"
    else:
        purpose_rule="세일즈 캠페인… 특정 제품 적극 언급, 혜택/증거/CTA 포함."
        info_label="제품 정보"
    length_rule={
        "아주 짧게":"헤드라인~10자, 본문 ≤40자",
        "짧게":"헤드라인 10~18자, 본문 ≤80자",
        "보통":"헤드라인 12~22자, 본문 ≤160자",
        "길게":"헤드라인 15~28자, 본문 ≤300자",
    }[length]
    schema={"type":"object","properties":{"variants":{"type":"array","items":{"type":"object",
            "properties":{"headline":{"type":"string"},"subheadline":{"type":"string"},
            "body":{"type":"string"},"cta":{"type":"string"},"hashtags":{"type":"string"}},
            "required":["headline","body","cta"]}}},"required":["variants"]}
    refine_block = f"""
[REFINE FROM THIS VARIANT]
{json.dumps(refine_from, ensure_ascii=False, indent=2)}
[TWEAKS]
{tweak or '특별한 미세조정 없음.'}
- 위 변형안을 기반으로 1개만 다시 작성.
""" if refine_from else ""
    sys = f"You are a senior Korean ad copywriter. Return ONLY JSON. Language: {lang}. Write {n_variants} variants."
    usr = f"""
[BRIEF]
- 목적: {purpose}
- {purpose_rule}
- 브랜드명: {brand or '미입력'}
- {('제품명: '+product_name) if (purpose=='세일즈' and product_name) else '제품명 지정 없음(브랜딩)'}
- {info_label}: {info_text or '미입력'}
- 톤: {tone}
- 키워드: {', '.join(keywords) if keywords else '없음'}
- 분량 가이드: {length_rule}
{refine_block}
[OUTPUT]
- {n_variants}안, 각: headline, subheadline(선택), body, cta, hashtags(선택)
- JSON only. schema: {json.dumps(schema, ensure_ascii=False)}
""".strip()
    return sys, usr

def call_gemini_ads(params, n_variants, refine_from=None, tweak=""):
    c=get_api_client(); sys,usr=build_prompt_ads(params,n_variants,refine_from,tweak)
    cfg=GenerateContentConfig(temperature=0.9, top_p=0.9, max_output_tokens=2048,
                              response_mime_type="application/json", system_instruction=sys)
    r=c.models.generate_content(model="gemini-2.0-flash", contents=usr, config=cfg)
    return json.loads(r.text or "{}") or {"variants":[]}

# ====== 숏폼 ======
def build_prompt_shortform(params,n_variants,refine_from=None,tweak=""):
    brand=params["brand"]; brand_info=params["brand_info"]; keywords=params["keywords"]
    category=params["category"]; duration=params["duration"]; lang=params["lang"]
    video_type=params["video_type"]; type_guide=VIDEO_TYPE_GUIDE.get(video_type,"")

    schema={"type":"object","properties":{"scripts":{"type":"array","items":{"type":"object",
        "properties":{
            "title":{"type":"string"},
            "duration_sec":{"type":"number"},
            "video_type":{"type":"string"},
            "scenes":{"type":"array","items":{"type":"object","properties":{
                "t":{"type":"string"},
                "visual":{"type":"string"},
                "onscreen":{"type":"string"},
                "narration":{"type":"string"},
                "sfx_bgm":{"type":"string"},
                "cta":{"type":"string"}
            },"required":["t","visual","onscreen","narration"]}},
            "hashtags":{"type":"string"}
        },
        "required":["title","duration_sec","video_type","scenes"]
    }}},"required":["scripts"]}

    refine_block = f"""
[REFINE FROM THIS SCRIPT]
{json.dumps(refine_from, ensure_ascii=False, indent=2)}
[TWEAKS]
{tweak or '특별한 미세조정 없음.'}
- 위 스크립트를 기반으로 1개만 다시 작성. 구조/길이 규칙은 유지.
""" if refine_from else ""

    density_rule = (
        "내레이션 밀도:\n"
        "- 씬당 35~70자, 전체 내레이션은 초당 9~12자 수준.\n"
        "- 모든 씬에 내레이션 포함(필수), 자막은 더 짧고 강렬하게.\n"
        "- 광고성 멘트 최소화, 밈/재치/속도감 우선. 브랜드/제품 언급은 절제(최대 1~2회)."
    )
    style_rule = (
        "스타일/톤:\n"
        "- 1초 Hook → 빠른 점프컷/하드컷, 패턴 인터럽트(사운드/밈) 활용.\n"
        "- 구어체·친근, 정보 1문장→예시 1컷 템포. CTA는 선택/소프트."
    )

    sys = f"""
You are a top-tier short-form scriptwriter for YouTube Shorts and Instagram Reels.
Write {n_variants} funny, fast, less-advertisy scripts for {duration} seconds.
Return ONLY valid JSON (schema below). Language: {lang}.
""".strip()

    usr = f"""
[INPUT]
- 브랜드명: {brand or '미입력'}
- 브랜드 정보: {brand_info or '미입력'}
- 키워드: {", ".join(keywords) if keywords else "없음"}
- 카테고리: {category or '미입력'}
- 목표 길이: {duration}초
- 숏폼 비디오 유형: {video_type}

[TYPE GUIDE]
{type_guide}

{refine_block}

[GUIDELINES]
- 1초 Hook → 전개(재미/정보/공감) → (선택) 마무리.
- 씬 길이 1~3초 위주, 총 {duration}초 이내.
- {density_rule}
- {style_rule}
- 해시태그 5~8개(브랜드·카테고리·콘셉트 혼합, 중복 금지).

[OUTPUT]
- scripts 배열로 {n_variants}개 생성.
- 각 script: title, duration_sec={duration}, video_type='{video_type}', scenes[ t, visual, onscreen, narration, sfx_bgm?, cta? ], hashtags.
- 반드시 JSON만 출력.
- schema:
{json.dumps(schema, ensure_ascii=False, indent=2)}
""".strip()
    return sys, usr

def call_gemini_shortform(params,n_variants,refine_from=None,tweak=""):
    c=get_api_client(); sys,usr=build_prompt_shortform(params,n_variants,refine_from,tweak)
    cfg=GenerateContentConfig(temperature=0.97, top_p=0.95, max_output_tokens=2800,
                              response_mime_type="application/json", system_instruction=sys)
    r=c.models.generate_content(model="gemini-2.0-flash", contents=usr, config=cfg)
    return json.loads(r.text or "{}") or {"scripts":[]}

# ====== SNS ======
def build_prompt_social(params,n_variants,refine_from=None,tweak=""):
    brand=params["brand"]; brand_info=params.get("brand_info",""); desired=params.get("desired_content",""); tone=params["tone"]
    schema={"type":"object","properties":{"posts":{"type":"array","items":{"type":"object",
        "properties":{"caption":{"type":"string"},"hashtags":{"type":"string"},
        "pinned_comment":{"type":"string"},"alt_text":{"type":"string"}},
        "required":["caption"]}}},"required":["posts"]}
    refine_block = f"""
[REFINE FROM THIS POST]
{json.dumps(refine_from, ensure_ascii=False, indent=2)}
[TWEAKS]
{tweak or '특별한 미세조정 없음.'}
- 위 포스트를 기반으로 1개만 다시 작성. 동일한 제약 준수.
""" if refine_from else ""
    desired_rule = f'- 아래 문구를 자연스럽게 반영: "{desired}"' if desired else "- 추가 반영 문구 없음."
    sys = (
        "You are the brand's voice. Write social captions as the BRAND speaking to its audience.\n"
        "- Do NOT say '운영자/담당자/관리자' or introduce yourself.\n"
        "- No meta comments about posting. Keep it natural, conversational, and on-brand.\n"
        f"Return ONLY JSON with {n_variants} posts."
    )
    usr = f"""
[INPUT]
- 브랜드명: {brand or '미입력'}
- 브랜드 정보(선택): {brand_info or '미입력'}
- 톤: {tone}
{refine_block}
[GUIDELINES]
- 2~4개의 짧은 문단, 질문/콜투인터랙션 자연스럽게 포함.
- 이모지는 절제하여 사용. {desired_rule}
- 해시태그 5~10개. 중복 금지. 본문 끝 또는 별도 줄 배치 가능.

[OUTPUT]
- posts 배열({n_variants}). schema: {json.dumps(schema, ensure_ascii=False)}
""".strip()
    return sys,usr

def call_gemini_social(params,n_variants,refine_from=None,tweak=""):
    c=get_api_client(); sys,usr=build_prompt_social(params,n_variants,refine_from,tweak)
    cfg=GenerateContentConfig(temperature=0.92, top_p=0.92, max_output_tokens=2200,
                              response_mime_type="application/json", system_instruction=sys)
    r=c.models.generate_content(model="gemini-2.0-flash", contents=usr, config=cfg)
    return json.loads(r.text or "{}") or {"posts":[]}

# =============== 사이드바 (A/B) ===============
with st.sidebar:
    st.markdown("""<div class="brand-title">🪄 AI Copywriter</div>""", unsafe_allow_html=True)
    st.markdown("**하위 서비스**")
    service = st.radio("메뉴", SERVICES, index=0, label_visibility="collapsed")

# 준비중 회색 처리
st.markdown("""
<script>
const dimReadyItems=()=>{const r=window.parent.document;
const ls=r.querySelectorAll('label[data-baseweb="radio"]'); if(!ls.length)return;
const tot=ls.length; ls.forEach((lb,i)=>{const s=lb.querySelector('span'); if(!s)return;
const t=s.textContent||""; if(t.includes("(준비중)")||i>=tot-3) lb.style.opacity="0.55";});};
setTimeout(dimReadyItems,300); setTimeout(dimReadyItems,900); setInterval(dimReadyItems,1500);
</script>
""", unsafe_allow_html=True)

# =============== 메인 (C) ===============
st.markdown("<div class='top-spacer'></div>", unsafe_allow_html=True)
left, right = st.columns([0.3, 0.7], gap="large")  # 3:7 비중

# --- 초기 세션 키 ---
init_keys = ["ads_params","ads_data","ads_regen",
             "sf_params","sf_data","sf_regen",
             "social_params","social_data","social_regen"]
for k in init_keys:
    st.session_state.setdefault(k, None if "regen" not in k else False)

# ------ 왼쪽 파라미터 영역 ------
with left:
    st.markdown(f"<div class='subtitle'>{html.escape(service)}</div>", unsafe_allow_html=True)
    st.markdown("<div class='section-title'>아래 내용을 입력해주세요.</div>", unsafe_allow_html=True)

    if service=="광고 카피 작성":
        purpose = st.selectbox("광고 목적을 선택해주세요", ["브랜딩","세일즈"])
        brand = st.text_input("브랜드명을 입력해주세요", placeholder="예) LumaSkin")
        product_name=""; info_label="브랜드에 대한 정보를 입력해주세요"; placeholder="타깃/스토리/철학/포지셔닝/가치/톤"
        if purpose=="세일즈":
            product_name = st.text_input("제품명을 입력해주세요", placeholder="예) 클리어틴 토너")
            info_label="제품에 대한 정보를 입력해주세요"; placeholder="타깃/성분/효능/사용감/가격/프로모션/USP"
        info_text = st.text_area(info_label, height=120, placeholder=placeholder)
        keywords_raw = st.text_input("연관된 키워드를 입력해주세요", placeholder="각질제거, 티트리, 맑게", help="콤마(,)로 구분")
        keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
        tone = st.selectbox("카피의 톤을 선택해주세요", TONE_OPTIONS, index=0)
        length = st.select_slider("길이", options=["아주 짧게","짧게","보통","길게"], value="보통")
        lang = st.selectbox("언어", ["한국어","영어"], index=0)
        n = st.number_input("버전 수", 1, 10, 3, 1)
        if st.button("🚀 생성하기", use_container_width=True, key="gen_ads_btn"):
            st.session_state["ads_params"]={"purpose":purpose,"brand":brand,"info_text":info_text,
                "keywords":keywords,"tone":tone,"length":length,"lang":lang,"product_name":product_name}
            st.session_state["ads_n"]=int(n)
            st.session_state["ads_regen"]=True
            st.session_state["ads_data"]=None

    elif service=="15초 숏폼 대본 작성":
        brand = st.text_input("브랜드 이름을 입력해주세요", placeholder="예) LumaSkin")
        brand_info = st.text_area("브랜드에 대한 정보를 입력해주세요.", height=120, placeholder="타깃/핵심 메시지/차별점/가격대/톤 등")
        st.markdown("**\\*구체적으로 입력해주시면 더 Fit한 대본이 만들어 집니다.**")
        keywords_raw = st.text_input("연관된 키워드를 입력해주세요", placeholder="각질제거, 티트리, 맑게")
        keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
        category = st.text_input("카테고리를 입력해주세요", placeholder="스킨케어, 가전, 식품")
        video_type = st.selectbox("숏폼 비디오 유형을 선택해주세요", VIDEO_TYPES, index=0)
        duration = st.slider("영상 시간 (5초~30초)", 5, 30, 15, 1)
        n = st.number_input("버전 개수", 1, 10, 3, 1)
        lang = st.selectbox("언어", ["한국어","영어"], index=0)
        if st.button("🚀 생성하기", use_container_width=True, key="gen_sf_btn"):
            st.session_state["sf_params"]={"brand":brand,"brand_info":brand_info,"keywords":keywords,
                "category":category,"video_type":video_type,"duration":duration,"lang":lang}
            st.session_state["sf_n"]=int(n)
            st.session_state["sf_regen"]=True
            st.session_state["sf_data"]=None

    elif service=="SNS 콘텐츠 작성":
        brand = st.text_input("브랜드 이름을 입력해주세요 (필수)", placeholder="예) LumaSkin")
        brand_info = st.text_area("브랜드에 대한 정보를 입력해주세요. (선택)", height=110,
                                  placeholder="선택: 타깃/브랜드 페르소나/차별점/프로모션 등")
        st.markdown("**\\*구체적으로 입력해주시면 더 Fit한 결과가 만들어 집니다.**")
        desired = st.text_area("원하시는 카피의 내용이 있다면 적어주세요.", height=90,
                               placeholder="예) '10월 한정, 배송비 무료' 꼭 넣어줘 / ‘티트리 진정’ 강조")
        tone = st.selectbox("카피의 톤을 선택해주세요", TONE_OPTIONS, index=0)
        n = st.number_input("버전 개수", 1, 10, 3, 1)
        if st.button("🚀 생성하기", use_container_width=True, key="gen_social_btn"):
            if not brand.strip():
                st.warning("브랜드 이름은 필수입니다.")
            else:
                st.session_state["social_params"]={"brand":brand.strip(),"brand_info":brand_info.strip(),
                    "desired_content":desired.strip(),"tone":tone}
                st.session_state["social_n"]=int(n)
                st.session_state["social_regen"]=True
                st.session_state["social_data"]=None

    elif service in READY_ONLY:
        st.info("해당 서비스는 현재 준비 중입니다.")
    else:
        st.info("선택한 서비스에 맞는 파라미터 폼이 여기에 표시됩니다.")

# ------ 오른쪽 결과 영역 ------
with right:
    # 왼쪽 Sub-title의 높이만큼 스페이서 추가 → 같은 라인에서 시작
    st.markdown("<div class='subtitle-spacer'></div>", unsafe_allow_html=True)
    st.markdown("<div class='section-title'>📝 결과물</div>", unsafe_allow_html=True)
    st.markdown('<div class="form-label">아래 내용을 확인해주세요</div>', unsafe_allow_html=True)

    # ---------- 렌더 함수들 ----------
    def render_variants_ads(data, params, key_prefix=""):
        variants=data.get("variants",[])
        if not variants: st.warning("생성된 변형안이 없습니다."); return
        for i,item in enumerate(variants,1):
            headline=item.get("headline","").strip()
            sub=(item.get("subheadline","") or "").strip()
            body_raw=(item.get("body","") or "").strip()
            cta=(item.get("cta","") or "").strip()
            hashtags_raw=(item.get("hashtags","") or "").strip()
            body,hashtags = extract_and_merge_hashtags(body_raw, hashtags_raw)

            lines=[]
            if headline: lines.append(f"[Headline] {headline}")
            if sub: lines.append(f"[Sub] {sub}")
            if body: lines.append(body)
            if cta: lines.append(f"[CTA] {cta}")
            if hashtags: lines.append(hashtags)
            copy_text="\n".join(lines)

            btn_id=f"{key_prefix}copy_ads_{i}"
            payload=_escape_js_text(copy_text)
            edit_key=f"{key_prefix}ads_{i}"

            st.markdown(f"""
            <div class="variant-card">
              <div class="variant-head">
                <div class="variant-index">#{i}</div>
                <div class="variant-actions"><button id="{btn_id}" class="copy-btn" title="복사하기">📋</button></div>
              </div>
              <div class="headline-strong"><strong>{html.escape(headline)}</strong></div>
              {f'<div class="subheadline">{html.escape(sub)}</div>' if sub else ''}
              {f'<div class="body">{html.escape(body)}</div>' if body else ''}
              <div class="meta">
                {f'<div class="cta"><b>CTA</b>: {html.escape(cta)}</div>' if cta else ''}
                {f'<div class="tags">{html.escape(hashtags)}</div>' if hashtags else ''}
              </div>
            </div>
            <script>
              (function(){{
                const el = window.parent.document.getElementById("{btn_id}");
                if (el) {{
                  el.onclick = async function() {{
                    try {{ await navigator.clipboard.writeText({payload}); el.innerText="✅"; setTimeout(()=>{{el.innerText="📋";}},1200); }}
                    catch(e){{ alert("복사 실패"); }}
                  }}
                }}
              }})();
            </script>
            """, unsafe_allow_html=True)

            # 수정 → 원본 교체
            if st.button("✏️ 이 변형안 수정하기", key=f"btn_{edit_key}"):
                st.session_state[f"show_edit_{edit_key}"]=True
            if st.session_state.get(f"show_edit_{edit_key}"):
                tweak = st.text_area(f"미세조정 프롬프트 입력 ({i})",
                                     placeholder="예) 헤드라인을 더 대담하게, CTA는 ‘지금 바로 경험하기’로.",
                                     key=f"tweak_{edit_key}")
                if st.button("반영해서 다시 생성", key=f"apply_{edit_key}"):
                    with st.spinner("미세조정 반영 중..."):
                        refined = call_gemini_ads(params, 1, refine_from=item, tweak=tweak)
                    new_item = (refined.get("variants") or [None])[0]
                    if new_item:
                        st.session_state["ads_data"]["variants"][i-1] = new_item
                        st.session_state[f"show_edit_{edit_key}"]=False
                        st.success("수정 반영 완료")
                        st.rerun()

    def render_shortform(data, params, key_prefix=""):
        scripts=data.get("scripts",[])
        if not scripts: st.warning("생성된 숏폼 대본이 없습니다."); return
        for idx,sc in enumerate(scripts,1):
            title=(sc.get("title","") or "").strip()
            duration=sc.get("duration_sec","")
            video_type=(sc.get("video_type","") or "").strip()
            scenes=sc.get("scenes",[])
            hashtags=(sc.get("hashtags","") or "").strip()

            lines=[f"[Title] {title}", f"[Type] {video_type}", f"[Duration] {duration}s",""]
            for s in scenes:
                t=s.get("t",""); visual=s.get("visual",""); ons=s.get("onscreen","")
                narration=s.get("narration",""); sfx=s.get("sfx_bgm",""); cta=s.get("cta","")
                lines += [f"{t} | VISUAL: {visual}", f"     ONSCREEN: {ons}", f"     NARRATION: {narration}"]
                if sfx: lines.append(f"     SFX/BGM: {sfx}")
                if cta: lines.append(f"     CTA: {cta}")
                lines.append("")
            if hashtags: lines.append(hashtags)
            copy_text="\n".join(lines)

            btn_id=f"{key_prefix}copy_sf_{idx}"
            payload=_escape_js_text(copy_text)
            edit_key=f"{key_prefix}sf_{idx}"

            st.markdown(f"""
            <div class="variant-card">
              <div class="variant-head">
                <div class="variant-index">#{idx} · {html.escape(title)} · {duration}s · {html.escape(video_type)}</div>
                <div class="variant-actions"><button id="{btn_id}" class="copy-btn" title="복사하기">📋</button></div>
              </div>
            """, unsafe_allow_html=True)

            for s in scenes:
                t=html.escape(s.get("t",""))
                visual=html.escape(s.get("visual",""))
                ons=html.escape(s.get("onscreen",""))
                narration=html.escape(s.get("narration",""))
                sfx=html.escape(s.get("sfx_bgm",""))
                cta=html.escape(s.get("cta",""))

                st.markdown(f"""
                <div class="scene">
                  <div class="scene-t">{t}</div>
                  <div class="scene-body">
                    <div><b>VISUAL</b> · {visual}</div>
                    <div><b>ONSCREEN</b> · {ons}</div>
                    <div><b>내레이션</b> · {narration}</div>
                    {f'<div><b>SFX/BGM</b> · {sfx}</div>' if sfx else ''}
                    {f'<div><b>CTA</b> · {cta}</div>' if cta else ''}
                  </div>
                </div>
                """, unsafe_allow_html=True)

            if hashtags: st.markdown(f"<div class='tags'>{html.escape(hashtags)}</div>", unsafe_allow_html=True)
            st.markdown(f"""
            </div>
            <script>
              (function(){{
                const el = window.parent.document.getElementById("{btn_id}");
                if (el) {{
                  el.onclick=async()=>{{try{{await navigator.clipboard.writeText({payload}); el.innerText="✅"; setTimeout(()=>{{el.innerText="📋";}},1200);}}catch(e){{alert("복사 실패");}}}};
                }}
              }})();
            </script>
            """, unsafe_allow_html=True)

            # 수정 → 원본 교체
            if st.button("✏️ 이 대본 수정하기", key=f"btn_{edit_key}"):
                st.session_state[f"show_edit_{edit_key}"]=True
            if st.session_state.get(f"show_edit_{edit_key}"):
                tweak=st.text_area(f"미세조정 프롬프트 입력 ({idx})",
                                   placeholder="예) Hook 더 빠르게, 밈 레퍼런스 추가, 내레이션은 더 타이트하게.",
                                   key=f"tweak_{edit_key}")
                if st.button("반영해서 다시 생성", key=f"apply_{edit_key}"):
                    with st.spinner("미세조정 반영 중..."):
                        refined=call_gemini_shortform(params,1,refine_from=sc,tweak=tweak)
                    new_script = (refined.get("scripts") or [None])[0]
                    if new_script:
                        st.session_state["sf_data"]["scripts"][idx-1] = new_script
                        st.session_state[f"show_edit_{edit_key}"]=False
                        st.success("수정 반영 완료")
                        st.rerun()

    def render_social(data, params, key_prefix=""):
        posts=data.get("posts",[])
        if not posts: st.warning("생성된 SNS 캡션이 없습니다."); return
        for i,p in enumerate(posts,1):
            caption_raw=(p.get("caption","") or "").strip()
            hashtags_raw=(p.get("hashtags","") or "").strip()
            pinned=(p.get("pinned_comment","") or "").strip()
            alt=(p.get("alt_text","") or "").strip()
            caption, hashtags = extract_and_merge_hashtags(caption_raw, hashtags_raw)
            safe_caption=html.escape(caption).replace("\n","<br>")

            lines=[caption]
            if hashtags: lines.append(hashtags)
            if pinned: lines.append(f"[Pinned] {pinned}")
            if alt: lines.append(f"[ALT] {alt}")
            copy_text="\n\n".join(lines)

            btn_id=f"{key_prefix}copy_social_{i}"
            payload=_escape_js_text(copy_text)
            edit_key=f"{key_prefix}social_{i}"

            st.markdown(f"""
            <div class="variant-card">
              <div class="variant-head">
                <div class="variant-index">#{i}</div>
                <div class="variant-actions"><button id="{btn_id}" class="copy-btn" title="복사하기">📋</button></div>
              </div>
              <div class="body">{safe_caption}</div>
              {f"<div class='tags'>{html.escape(hashtags)}</div>" if hashtags else ""}
              {f"<div class='cta'><b>Pinned</b>: {html.escape(pinned)}</div>" if pinned else ""}
              {f"<div class='subheadline'><i>ALT</i>: {html.escape(alt)}</div>" if alt else ""}
            </div>
            <script>
              (function(){{
                const el = window.parent.document.getElementById("{btn_id}");
                if (el) {{
                  el.onclick=async()=>{{try{{await navigator.clipboard.writeText({payload}); el.innerText="✅"; setTimeout(()=>{{el.innerText="📋";}},1200);}}catch(e){{alert("복사 실패");}}}};
                }}
              }})();
            </script>
            """, unsafe_allow_html=True)

            # 수정 → 원본 교체
            if st.button("✏️ 이 게시글 수정하기", key=f"btn_{edit_key}"):
                st.session_state[f"show_edit_{edit_key}"]=True
            if st.session_state.get(f"show_edit_{edit_key}"):
                tweak=st.text_area(f"미세조정 프롬프트 입력 ({i})",
                                   placeholder="예) 첫 문장을 질문형으로, 해시태그 6개로 간결하게. 운영자/담당자 표현 금지.",
                                   key=f"tweak_{edit_key}")
                if st.button("반영해서 다시 생성", key=f"apply_{edit_key}"):
                    with st.spinner("미세조정 반영 중..."):
                        refined=call_gemini_social(params,1,refine_from=p,tweak=tweak)
                    new_post = (refined.get("posts") or [None])[0]
                    if new_post:
                        st.session_state["social_data"]["posts"][i-1] = new_post
                        st.session_state[f"show_edit_{edit_key}"]=False
                        st.success("수정 반영 완료")
                        st.rerun()

    # ---------- 생성/표시 로직 ----------
    if service=="광고 카피 작성" and st.session_state.get("ads_params"):
        if st.session_state.get("ads_regen"):
            with st.spinner("LLM이 카피라이팅을 작성 중..."):
                data = call_gemini_ads(st.session_state["ads_params"], st.session_state.get("ads_n",3))
            st.session_state["ads_data"]=data
            st.session_state["ads_regen"]=False
        if st.session_state.get("ads_data"):
            render_variants_ads(st.session_state["ads_data"], st.session_state["ads_params"])
        else:
            st.caption("결과가 아직 없습니다. 왼쪽에서 생성하기를 눌러주세요.")

    elif service=="15초 숏폼 대본 작성" and st.session_state.get("sf_params"):
        if st.session_state.get("sf_regen"):
            with st.spinner("LLM이 숏폼 대본을 작성 중..."):
                data = call_gemini_shortform(st.session_state["sf_params"], st.session_state.get("sf_n",3))
            st.session_state["sf_data"]=data
            st.session_state["sf_regen"]=False
        if st.session_state.get("sf_data"):
            render_shortform(st.session_state["sf_data"], st.session_state["sf_params"])
        else:
            st.caption("결과가 아직 없습니다. 왼쪽에서 생성하기를 눌러주세요.")

    elif service=="SNS 콘텐츠 작성" and st.session_state.get("social_params"):
        if st.session_state.get("social_regen"):
            with st.spinner("LLM이 SNS 캡션을 작성 중..."):
                data = call_gemini_social(st.session_state["social_params"], st.session_state.get("social_n",3))
            st.session_state["social_data"]=data
            st.session_state["social_regen"]=False
        if st.session_state.get("social_data"):
            render_social(st.session_state["social_data"], st.session_state["social_params"])
        else:
            st.caption("결과가 아직 없습니다. 왼쪽에서 생성하기를 눌러주세요.")
    else:
        st.caption("왼쪽 파라미터를 설정하고 ‘생성하기’를 누르면 결과가 여기에 표시됩니다.")

# =============== 스타일 ===============
st.markdown("""
<style>
  .block-container { padding-top: 2.0rem !important; }
  .top-spacer { height: 4px; }
  section[data-testid="stSidebar"] { min-width: 260px; width: 260px; }

  /* 사이드바 브랜드 타이틀 */
  .brand-title{ font-size: 1.6rem; font-weight: 800; line-height: 1.2; margin: 4px 0 14px 0; }

  /* Sub Title (서비스명 - 크게) */
  .subtitle{
    font-size: 2.2rem;
    font-weight: 900;
    line-height: 1.15;
    margin: 0 0 8px 0;
  }

  /* 왼쪽/오른쪽 섹션 타이틀(폰트 한 단계 축소) */
  .section-title{
    font-size: 1.1rem;   /* 줄인 사이즈 */
    font-weight: 800;
    margin: 0 0 8px 0;
    color: rgba(0,0,0,.9);
  }

  /* 오른쪽 상단 정렬용 스페이서 (좌측 Sub-title 높이와 맞춤) */
  .subtitle-spacer{ height: 44px; }  /* 필요시 40~48px 사이로 미세조정 */

  .form-label{ font-weight: 600; font-size: 0.9rem; margin: .25rem 0 .35rem 0; display:block; color:rgba(0,0,0,.9); }

  .variant-card{ background:#f8faff; border:1.5px solid #e4ecff; border-radius:14px; padding:14px; margin-bottom:14px; }
  .variant-head{ display:flex; align-items:center; justify-content:space-between; margin-bottom:6px; }
  .variant-index{ font-weight:700; opacity:.75; }
  .variant-actions{ display:flex; gap:8px; }
  .copy-btn{ border:none; background:#eef3ff; border-radius:10px; padding:6px 10px; cursor:pointer; }
  .copy-btn:hover{ background:#e1e9ff; }

  .headline-strong{ font-size:1.6rem; font-weight:800; line-height:1.1; margin:4px 0 8px 0; word-break:keep-all; }

  .scene{ border:1px dashed #cfe0ff; border-radius:10px; padding:10px 12px; margin:8px 0; background:#fff; }
  .scene-t{ font-weight:700; font-size:.95rem; color:#213; margin-bottom:6px; }
  .scene-body{ font-size:.95rem; display:grid; gap:4px; }
  .tags{ opacity:.85; margin-top:8px; }
</style>
""", unsafe_allow_html=True)
