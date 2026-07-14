#필요한 모듈 추가
import streamlit as st
from openai import OpenAI

#ai응답 요청가능 긴글요약
def askGPT(prompt,apikey):
    client= OpenAI(api_key=apikey) #시용자가 입력한 openai api key 사용

    #AI 답변 지침을 정의하기(프롬프트 엔지니어링)
    instruction='''
    **role**
    한국어로 글을 요약하는 전문 AI.

    **task**
    - 전달된 글을 한글로 요약
    - 핵심 개념(Concepts)와 주장(Arguments)을 중심으로 텍스트를 요약
    - 개념과 주제별로 3줄이내로 요약
    - bullet 점을 이용
    - 이해하기 쉽게 작성
    '''

    # response= client.chat.completions.create(
    #     model='gpt-4o-mini',
    #     messages=[
    #         {'role':'system', 'content':'instruction'},
    #         {'role':'user','content':'prompt'}
    #     ]
    # )

    response= client.responses.create(
        model='gpt-4o-mini',
        instructions=instruction,
        input=prompt,
    )
    return response.output_text

def main():
    st.set_page_config(page_title='AI 요약 프로그램')
    #매번 api_key를 입력받으면 번거로우니 st.session_state에 저장한다.
    if "OPENAI_API" not in st.session_state:
        st.session_state['OPENAI_API']= ''

    #사이드바
    with st.sidebar:
        openai_apikey= st.text_input(label='OPENAI API키',placeholder='openai api플랫폼에서 발급한 API를 입력하세요', value='', type='password')
        # 시용자가 입력한 키를 session_state에 저장
        if openai_apikey:
            st.session_state['OPENAI_API']=openai_apikey
        st.markdown('---')

    # 메인공간
    st.header('AI 글 요약 프로그램╰(*°▽°*)╯')
    st.markdown('---')

    text= st.text_area('요약할 글을 입력하세요.')
    if st.button('요약'):
        with st.spinner('요약중입니다.'):
            response= askGPT(prompt=text, apikey=openai_apikey)
            st.info(response)

if __name__=='__main__':
    main()