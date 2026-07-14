#화경변수 .env파일의 openai api key의 값을 읽어오는 모듈 사용
# from dotenv import load_dotenv
# load_dotenv()

from openai import OpenAI
import streamlit as st

# api키 읽어오기 streamlit cloud의 secret에 저장한 변수
if "OPENAI_API_KEY" in st.secrets:
    api_key= st.secrets['OPENAI_API_KEY']
client = OpenAI(api_key=api_key)

#사용자: '질문'을 파라미터로 받아 OPENAI API로 응답한 글씨를 리턴해주는 기능함수 만들기
def get_ai_response(question):
    response = client.responses.create(
        model='gpt-4o-mini',
        max_output_tokens=1000,
        temperature=1.0,
        instructions='''
        너는 이름이 '유능한 박사봇'인 AI 학습 도우미다.
        사용자의 질문에 초보자도 이해할 수 있도록
        간단하고 친절하게 설명한다.

        코드 질문을 받으면 다음 순서로 설명한다.
        1. 코드의 역할
        2. 실행 흐름
        3. 중요한 문법
        4. 자주 발생하는 실수
        ''',
        input=question,
    )
    return response.output_text

st.set_page_config(
    page_title='유능한 박사봇',
    page_icon='./logo/logo.png'
)

#화면을 2개의 영역으로 분리
col1, col2 = st.columns([1.2, 4.8])

with col1:
    st.image('./logo/logo.png', width=200)

with col2:
    st.markdown(
        '''
        <h1 style="margin-bottom:0;">유능한 박사봇</h1>
        <p style="color:gray; margin-top:0;">
            어려운 내용을 이해하기 쉽게 알려드립니다.
        </p>
        ''',
        unsafe_allow_html=True
    )

st.markdown('---')

#a.messages라는 이름의 변수가 st.session_state에 있는지 확인 후 첫 메세지 저장
if 'messages' not in st.session_state:
    st.session_state.messages = [
        {
            'role': 'assistant',
            'content': '안녕하세요. 무엇이든 물어보세요.'
        }
    ]
for msg in st.session_state.messages:
    with st.chat_message(msg['role']):
        st.markdown(msg['content'])


question = st.chat_input('질문을 입력하세요.')

if question:
    question = question.replace('\n', '  \n')

    # 사용자 질문 저장
    st.session_state.messages.append({
        'role': 'user',
        'content': question
    })

    # 사용자 질문 출력
    st.chat_message('user').markdown(question)

    # AI 응답 받기
    with st.spinner('응답 중이니 기다려 주세요.'):
        response = get_ai_response(question=question)

    # AI 응답 저장
    st.session_state.messages.append({
        'role': 'assistant',
        'content': response
    })

    # AI 응답 출력
    st.chat_message('assistant').markdown(response)

    #[배포] 스트림리으로 만든 웹엡을 배포[streamlit은 기본적으로 html/css/js변환해저는 기능]

    #streamlit Community Cloud 배포
    #프로젝트 github에 업로드
    #streamlit cloud접속 및(github계정 로그인)
    #new app 버튼을 클릭후 fithub저장소를 선택
    #그러면 자동으로 배포노딘다. 일주수정 가능

    #외부 모듈을 사용했다면 에러가 발생
    # 직접 설피는 안되나 특정 이름의 문서를 주면 이를 기반으로 자동 설치
    # 파이썬의 모듈 목록중에 저장해놓은 문서 requirements.txt를 만들고 시행
    #외부 api키를 사용한다면 에러 발생 .env파일이 업로드 도면 안되어서
    # streamlit cloud에서 배포된 프로젝트마다 사용한 인증키나 비밀번호 같은 정보들을
    # 설정해 놓을 수 있는 기능이 제공된다.