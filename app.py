import streamlit as st
import requests

# Интерфейс Streamlit
st.title("AI Search Assistant")
st.write("Введите запрос для поиска статей по искусственному интеллекту")

# Поле для ввода запроса
query = st.text_input("Поиск:", placeholder="Например, нейронные сети")

# Кнопка поиска
if st.button("Найти"):
    if query:
        # Вызов backend API
        try:
            response = requests.post("http://localhost:5000/search", json={"query": query})
            results = response.json().get("results", [])
            
            # Отображение результатов
            if results:
                st.subheader("Результаты поиска:")
                for result in results:
                    st.markdown(f"**{result['title']}**")
                    st.write(result['summary'])
                    st.markdown(f"[Читать статью]({result['link']})")
                    st.write("---")
            else:
                st.warning("Ничего не найдено. Попробуйте другой запрос.")
        except Exception as e:
            st.error(f"Ошибка: {str(e)}. Проверьте, запущен ли backend.")
    else:
        st.warning("Введите запрос!")