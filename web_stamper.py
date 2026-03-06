import streamlit as st
import fitz
from PIL import Image
import io
from streamlit_image_coordinates import streamlit_image_coordinates

# 页面基本设置
st.set_page_config(page_title="合同在线盖章工具", layout="wide")
st.title("📜 合同在线盖章工具 - Web版")

# 初始化状态
if "stamp_positions" not in st.session_state:
    st.session_state.stamp_positions =[]
if "current_page" not in st.session_state:
    st.session_state.current_page = 0

# --- 侧边栏：文件上传与控制 ---
with st.sidebar:
    st.header("1. 上传文件")
    uploaded_pdf = st.file_uploader("选择 PDF 文件", type=["pdf"])
    uploaded_stamp = st.file_uploader("选择 电子章 (PNG)", type=["png"])

    st.header("2. 骑缝章设置")
    # 【修复 2】：把骑缝章变成一个开关选项，而不是按钮
    add_ride_stamp = st.checkbox("✅ 同时加盖【骑缝章】", value=False)
    ride_pos = st.slider("骑缝章垂直位置 (%)", 0, 100, 50)
    
    st.header("3. 操作")
    if st.button("撤销上一个普通章"):
        if st.session_state.stamp_positions:
            st.session_state.stamp_positions.pop()
            st.rerun()

    if st.button("清空所有章"):
        st.session_state.stamp_positions =[]
        st.rerun()

# --- 主界面：预览与操作 ---
if uploaded_pdf and uploaded_stamp:
    # 1. 预处理电子章（85%透明度）
    stamp_img = Image.open(uploaded_stamp).convert("RGBA")
    datas = stamp_img.getdata()
    new_data =[
        (255, 255, 255, 0) if item[0] > 200 and item[1] > 200 and item[2] > 200 
        else (item[0], item[1], item[2], 175) 
        for item in datas
    ]
    stamp_img.putdata(new_data)
    
    stamp_byte_arr = io.BytesIO()
    stamp_img.save(stamp_byte_arr, format='PNG')
    stamp_bytes = stamp_byte_arr.getvalue()

    # 2. 读取 PDF（使用 getvalue 保证每次刷新拿到的都是最干净的原文件）
    doc = fitz.open(stream=uploaded_pdf.getvalue(), filetype="pdf")
    total_pages = len(doc)

    # 3. 翻页控制
    col1, col2, col3 = st.columns([1, 2, 1])
    with col1:
        if st.button("⬅️ 上一页") and st.session_state.current_page > 0:
            st.session_state.current_page -= 1
            st.rerun()
    with col2:
        st.write(f"**当前页码：{st.session_state.current_page + 1} / {total_pages}** (提示：点击下方图片即可盖普通章)")
    with col3:
        if st.button("下一页 ➡️") and st.session_state.current_page < total_pages - 1:
            st.session_state.current_page += 1
            st.rerun()

    # 4. 渲染当前页预览图
    page = doc[st.session_state.current_page]
    pix = page.get_pixmap(dpi=150)
    img_data = pix.tobytes("png")
    preview_img = Image.open(io.BytesIO(img_data)).convert("RGBA")
    
    ratio_x = page.rect.width / preview_img.width
    ratio_y = page.rect.height / preview_img.height

    # 【修复 1：印章预览大小同步】
    stamp_size_pt = 120 # 最终导出 PDF 里的物理大小
    # 根据页面的缩放比例，反推出预览图里的印章应该显示多大
    preview_stamp_w = int(stamp_size_pt / ratio_x)
    preview_stamp_h = int(stamp_size_pt / ratio_y)
    stamp_resized = stamp_img.resize((preview_stamp_w, preview_stamp_h))

    # 把这页已经盖过的章，画在预览图上
    for pos in st.session_state.stamp_positions:
        if pos['page'] == st.session_state.current_page:
            paste_x = int(pos['x'] - preview_stamp_w / 2)
            paste_y = int(pos['y'] - preview_stamp_h / 2)
            preview_img.paste(stamp_resized, (paste_x, paste_y), stamp_resized)

    # 5. 获取图片点击坐标
    value = streamlit_image_coordinates(preview_img, key=f"canvas_{st.session_state.current_page}")

    if value is not None:
        click_x = value["x"]
        click_y = value["y"]
        if not st.session_state.stamp_positions or \
           (st.session_state.stamp_positions[-1]['x'] != click_x or st.session_state.stamp_positions[-1]['y'] != click_y):
            st.session_state.stamp_positions.append({
                'page': st.session_state.current_page,
                'x': click_x,
                'y': click_y,
                'real_x': click_x * ratio_x, 
                'real_y': click_y * ratio_y
            })
            st.rerun() 

    st.divider()

    # --- 最终合并导出逻辑 ---
    st.subheader("4. 生成最终文件")
    
    # 后台静默处理：在内存中将两种章一起盖在干净的 doc 上
    # (A) 先盖普通章
    for pos in st.session_state.stamp_positions:
        target_page = doc[pos['page']]
        rx, ry = pos['real_x'], pos['real_y']
        rect = fitz.Rect(rx - stamp_size_pt/2, ry - stamp_size_pt/2, rx + stamp_size_pt/2, ry + stamp_size_pt/2)
        target_page.insert_image(rect, stream=stamp_bytes)
    
    # (B) 如果勾选了开关，再盖骑缝章
    if add_ride_stamp:
        w, h = stamp_img.size
        for i in range(total_pages):
            slice_img = stamp_img.crop((i*(w/total_pages), 0, (i+1)*(w/total_pages), h))
            byte_io = io.BytesIO()
            slice_img.save(byte_io, format="PNG")
            rect = fitz.Rect(doc[i].rect.width-40, doc[i].rect.height*(ride_pos/100)-50, doc[i].rect.width, doc[i].rect.height*(ride_pos/100)+50)
            doc[i].insert_image(rect, stream=byte_io.getvalue())
    
    # 将处理好的文档转为字节流准备下载
    output = io.BytesIO()
    doc.save(output)
    
    # 一键下载大按钮
    st.download_button(
        label="📥 一键下载最终【已盖章】合同", 
        data=output.getvalue(), 
        file_name="已盖章合同.pdf", 
        mime="application/pdf", 
        type="primary", 
        use_container_width=True
    )

else:
    st.info("👈 请先在左侧上传 PDF 合同和 PNG 电子章。")