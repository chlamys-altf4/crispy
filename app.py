import streamlit as st
import pandas as pd
import requests
import pydeck as pdk
import numpy as np

# 페이지 기본 설정
st.set_page_config(page_title="한반도 실시간 비행기 추적", layout="wide")

st.title("✈️ 한반도 상공 실시간 비행기 이상 탐지 웹앱")
st.write("OpenSky API 데이터에 Z-score 통계 기법을 적용하여 급강하 중인 비행기를 자동으로 감지합니다.")

# -----------------------------------------------------------
# 1. 사이드바 UI 설정
# -----------------------------------------------------------
st.sidebar.header("⚙️ 컨트롤 타워")
refresh_button = st.sidebar.button("🔄 실시간 데이터 새로고침")

st.sidebar.markdown("---")
st.sidebar.subheader("🚨 이상 탐지 설정")

z_threshold = st.sidebar.slider(
    "급강하 감지 Z-score 기준값", 
    min_value=-5.0, max_value=5.0, value=-3.0, step=0.1
)

# -----------------------------------------------------------
# 2. 데이터 수집 (오직 100% 실제 데이터만 요청)
# -----------------------------------------------------------
@st.cache_data(ttl=15)
def get_real_flight_data():
    # 문제가 발생했던 인증 전용 서버를 거치지 않고, 데이터 본 서버에 직접 요청합니다.
    url = "https://opensky-network.org/api/states/all"
    params = {"lamin": 33.0, "lamax": 39.0, "lomin": 124.0, "lomax": 132.0}
    
    try:
        # 1. 제공해주신 정보로 다이렉트 인증을 시도합니다.
        response = requests.get(
            url, 
            params=params, 
            auth=("chlamys-api-client", "r0CFXJ7bhucYiqrDp2ct4zyugkTp0QbT"),
            timeout=10
        )
        
        # 2. 인증이 거부될 경우(401, 403), 자격 증명 없이 익명 무료 요청으로 재시도합니다.
        if response.status_code in [401, 403]:
            response = requests.get(url, params=params, timeout=10)
            
        if response.status_code == 200:
            data = response.json()
            if data and data.get("states"):
                return data["states"]
            else:
                st.warning("API 통신은 성공했지만, 현재 설정된 영역에 추적 가능한 비행기 데이터가 없습니다.")
                return []
        else:
            st.error(f"🚨 API 서버에서 데이터를 거부했습니다. (상태 코드: {response.status_code})")
            return []
            
    except requests.exceptions.Timeout:
        st.error("🚨 API 서버 응답 시간 초과(Timeout). Streamlit Cloud의 IP 주소가 OpenSky 서버에 의해 차단되었습니다. 로컬 환경에서 실행해주세요.")
        return []
    except Exception as e:
        st.error(f"🚨 통신 오류 발생: {e}")
        return []

raw_data = get_real_flight_data()

# -----------------------------------------------------------
# 3. 데이터 전처리 및 Z-score 계산
# -----------------------------------------------------------
if len(raw_data) > 0:
    columns = [
        'icao24', 'callsign', 'origin_country', 'time_position', 'last_contact',
        'longitude', 'latitude', 'baro_altitude', 'on_ground', 'velocity',
        'true_track', 'vertical_rate', 'sensors', 'geo_altitude', 'squawk', 'spi', 'position_source'
    ]
    df = pd.DataFrame(raw_data, columns=columns)
    
    df = df[['callsign', 'longitude', 'latitude', 'baro_altitude', 'velocity', 'vertical_rate']]
    df = df.dropna(subset=['longitude', 'latitude', 'vertical_rate'])
    df['callsign'] = df['callsign'].astype(str).str.strip().replace('', '알 수 없음')

    if not df.empty:
        mean_vr = df['vertical_rate'].mean()
        std_vr = df['vertical_rate'].std()
        
        if std_vr > 0:
            df['z_score'] = (df['vertical_rate'] - mean_vr) / std_vr
        else:
            df['z_score'] = 0.0

        df['status'] = df['z_score'].apply(lambda z: '위험(급강하)' if z <= z_threshold else '정상')

        def assign_color(status):
            if status == '위험(급강하)':
                return [255, 0, 0, 255] # 빨간색
            return [255, 200, 0, 180]   # 노란색
            
        df['color'] = df['status'].apply(assign_color)

        diving_count = len(df[df['status'] == '위험(급강하)'])
        st.sidebar.success(f"현재 추적 비행기: {len(df)}대")
        if diving_count > 0:
            st.sidebar.error(f"⚠️ 급강하 감지: {diving_count}대!!")
        else:
            st.sidebar.info("✅ 현재 특이 이상 징후 없음")

        # -----------------------------------------------------------
        # 4. Pydeck 3D 지도 시각화
        # -----------------------------------------------------------
        view_state = pdk.ViewState(latitude=36.0, longitude=128.0, zoom=6, pitch=45)

        layer = pdk.Layer(
            "ScatterplotLayer",
            data=df,
            get_position="[longitude, latitude]",
            get_radius=6000,
            get_fill_color="color", 
            pickable=True
        )

        tooltip = {
            "html": """
            <b>콜사인:</b> {callsign} <br/> 
            <b>상태:</b> {status} <br/>
            <b>수직 속도:</b> {vertical_rate:.2f} m/s <br/>
            <b>Z-score:</b> {z_score:.2f} <br/>
            <b>현재 고도:</b> {baro_altitude:.0f} m
            """,
            "style": {"backgroundColor": "black", "color": "white"}
        }

        r = pdk.Deck(
            layers=[layer], 
            initial_view_state=view_state, 
            tooltip=tooltip, 
            map_style="dark" 
        )

        st.pydeck_chart(r)
        
        # -----------------------------------------------------------
        # 5. 데이터 테이블 확인
        # -----------------------------------------------------------
        st.subheader("📊 실시간 항공 통계 및 데이터")
        col1, col2 = st.columns(2)
        with col1:
            st.metric(label="평균 수직 속도", value=f"{mean_vr:.2f} m/s")
        with col2:
            st.metric(label="수직 속도 표준편차", value=f"{std_vr:.2f}")
            
        st.dataframe(df[['callsign', 'status', 'z_score', 'vertical_rate', 'baro_altitude', 'velocity']])
    else:
        st.warning("현재 범위 내에 유효한 고도/속도 데이터가 있는 비행기가 없습니다.")
else:
    st.error("데이터를 화면에 표시할 수 없습니다.")
