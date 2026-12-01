import streamlit as st
import pandas as pd
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime
import json
import os
import io

# 1. CONFIGURACIÓN DE PÁGINA STREAMLIT
st.set_page_config(
    page_title="HaypuntoLive - Centro de Control",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# 2. TABLA CORPORATIVA DE USUARIOS AUTORIZADOS
USUARIOS_AUTORIZADOS = {
    "admin": "haypunto2026",
    "jtovar": "jtovar2026*",
    "cobranza": "cobranza2026",
    "coordinador": "pos2026"
}

# 3. CONEXIÓN BLINDADA A FIREBASE FIRESTORE
@st.cache_resource
def iniciar_firebase():
    if not firebase_admin._apps:
        cred_dict = None

        if "firebase" in st.secrets:
            raw_secret = st.secrets["firebase"]
            if isinstance(raw_secret, str):
                cred_dict = json.loads(raw_secret)
            else:
                cred_dict = dict(raw_secret)
        elif "type" in st.secrets and st.secrets["type"] == "service_account":
            cred_dict = dict(st.secrets)
        elif os.path.exists("firebase_key.json"):
            with open("firebase_key.json", "r", encoding="utf-8") as f:
                cred_dict = json.load(f)

        if not cred_dict:
            raise ValueError("No se encontraron credenciales válidas en st.secrets ni en firebase_key.json")

        if "private_key" in cred_dict and isinstance(cred_dict["private_key"], str):
            cred_dict["private_key"] = cred_dict["private_key"].replace("\\n", "\n")

        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)

    return firestore.client()

try:
    db = iniciar_firebase()
except Exception as e:
    st.error(f"Error conectando con la base de datos de Firebase: {e}")
    st.stop()

# 4. FUNCIONES DE CONSULTA REAL A FIREBASE (FILTRANDO FILAS 'TOTAL')
@st.cache_data(ttl=60)
def cargar_datos_cartera():
    docs = db.collection("deudas").stream()
    registros = []
    for doc in docs:
        serial_id = doc.id.strip().upper()
        # Ignoramos filas de sumatoria que vienen del Excel de cobranzas
        if serial_id in ["TOTAL", "TOTAL:", "SUBTOTAL"]:
            continue

        d = doc.to_dict()
        d["serial"] = doc.id
        d["monto"] = float(d.get("monto", 0.0) or 0.0)
        d["cliente"] = d.get("cliente", "Sin nombre")
        d["rif"] = d.get("rif", "---")
        d["cuotas"] = d.get("cuotas", 0)
        registros.append(d)
    return pd.DataFrame(registros)

@st.cache_data(ttl=60)
def cargar_historial_notificaciones():
    docs = db.collection("historial_notificaciones").limit(100).stream()
    historial = []
    for doc in docs:
        h = doc.to_dict()
        fecha = h.get("fecha_hora")
        fecha_str = fecha.strftime("%d/%m/%Y %H:%M:%S") if hasattr(fecha, "strftime") else "Reciente"
        historial.append({
            "Fecha y Hora": fecha_str,
            "Serial POS": h.get("serial", "---"),
            "RIF": h.get("rif", "---"),
            "Evento / Notificación": h.get("tipo_notificacion", "---")
        })
    return pd.DataFrame(historial)

# 5. CONTROL DE SESIÓN (LOGIN PRIVADO)
if "autenticado" not in st.session_state:
    st.session_state.autenticado = False
if "usuario_activo" not in st.session_state:
    st.session_state.usuario_activo = ""

def formulario_login():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h2 style='text-align: center; color: #FFA500;'>🔒 Acceso Restringido - HaypuntoLive</h2>", unsafe_allow_html=True)
        st.markdown("<p style='text-align: center; color: #888;'>Ingrese con su usuario y contraseña autorizados.</p>", unsafe_allow_html=True)
        
        with st.form("form_login"):
            usuario_input = st.text_input("Usuario")
            clave_input = st.text_input("Contraseña", type="password")
            btn_entrar = st.form_submit_button("Iniciar Sesión", use_container_width=True)

            if btn_entrar:
                user_limpio = usuario_input.strip().lower()
                clave_limpia = clave_input.strip()

                if user_limpio in USUARIOS_AUTORIZADOS and USUARIOS_AUTORIZADOS[user_limpio] == clave_limpia:
                    st.session_state.autenticado = True
                    st.session_state.usuario_activo = user_limpio
                    st.rerun()
                else:
                    st.error("Credenciales incorrectas. Verifique su usuario o contraseña.")

if not st.session_state.autenticado:
    formulario_login()
    st.stop()

# ==============================================================================
# PANEL PRINCIPAL (USUARIO AUTENTICADO)
# ==============================================================================

col_header, col_refresh, col_logout = st.columns([6, 2, 2])
with col_header:
    st.title("📡 HaypuntoLive - Panel Maestro")
    st.caption(f"Sesión activa: **{st.session_state.usuario_activo.upper()}** | Monitoreo de Cartera Vencida y Campañas POS")
with col_refresh:
    if st.button("🔄 Actualizar Datos", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
with col_logout:
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state.autenticado = False
        st.session_state.usuario_activo = ""
        st.rerun()

st.divider()

tab_kpis, tab_busqueda, tab_campanas = st.tabs([
    "📊 Indicadores de Deuda",
    "🔍 Consulta por Serial",
    "📢 Campañas y Comunicados"
])

# ------------------------------------------------------------------------------
# PESTAÑA 1: INDICADORES DE CARTERA MOROSA (SIN BARRA IRREAL DE SOLVENTES)
# ------------------------------------------------------------------------------
with tab_kpis:
    st.subheader("Estado General de la Cartera con Deuda")
    
    with st.spinner("Sincronizando registros desde Firebase..."):
        df_cartera = cargar_datos_cartera()
        df_historial = cargar_historial_notificaciones()

    if not df_cartera.empty:
        # Filtramos estrictamente los equipos que poseen deuda activa (> $0)
        df_morosos = df_cartera[df_cartera["monto"] > 0]
        total_morosos = len(df_morosos)
        deuda_leve = len(df_morosos[df_morosos["monto"] <= 120])
        deuda_grave = len(df_morosos[df_morosos["monto"] > 120])
        monto_total_usd = df_morosos["monto"].sum()

        # Tarjetas Ejecutivas enfocadas 100% en Cobranzas
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Deuda Total por Cobrar", f"USD ${monto_total_usd:,.2f}")
        c2.metric("Total POS con Deuda", f"{total_morosos:,} POS")
        c3.metric("Deuda Preventiva (≤ $120)", f"{deuda_leve:,} POS", delta="1 a 3 cuotas", delta_color="off")
        c4.metric("Mora Grave (> $120)", f"{deuda_grave:,} POS", delta="Riesgo suspensión", delta_color="inverse")

        st.divider()

        col_graf, col_top = st.columns([1, 1])

        with col_graf:
            st.markdown("#### Distribución de Cartera Morosa")
            df_chart = pd.DataFrame({
                "Tramo de Deuda": ["Cuota Pendiente (≤ $120)", "Mora Grave (> $120)"],
                "Cantidad de POS": [deuda_leve, deuda_grave]
            }).set_index("Tramo de Deuda")
            st.bar_chart(df_chart, color="#FFA500")

        with col_top:
            st.markdown("#### Top 10 Comercios con Mayor Saldo Pendiente")
            df_top10 = df_morosos.sort_values(by="monto", ascending=False).head(10)
            if not df_top10.empty:
                st.dataframe(
                    df_top10[["serial", "cliente", "rif", "cuotas", "monto"]].rename(
                        columns={"serial": "Serial", "cliente": "Comercio", "rif": "RIF", "cuotas": "Cuotas", "monto": "Deuda (USD)"}
                    ),
                    use_container_width=True,
                    hide_index=True
                )

        csv_cartera = df_morosos.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Descargar Reporte de Deudores (CSV)",
            data=csv_cartera,
            file_name=f"deudores_haypunto_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )
    else:
        st.info("No hay registros de deuda cargados actualmente en Firebase.")

    st.divider()

    st.markdown("#### 📡 Últimas Confirmaciones Recibidas desde los POS en Calle")
    if not df_historial.empty:
        st.dataframe(df_historial, use_container_width=True, hide_index=True)
    else:
        st.caption("Aún no hay eventos recientes registrados en el historial.")

# ------------------------------------------------------------------------------
# PESTAÑA 2: CONSULTA POR SERIAL
# ------------------------------------------------------------------------------
with tab_busqueda:
    st.subheader("Verificar Estatus de un Terminal Específico")
    serial_buscado = st.text_input("Ingrese el Serial del Hardware (ej: NDB300004370):").strip().upper()

    if st.button("Buscar en Firebase", use_container_width=True):
        if not serial_buscado:
            st.warning("Por favor ingrese un número de serial válido.")
        else:
            doc_ref = db.collection("deudas").document(serial_buscado).get()
            if doc_ref.exists:
                datos = doc_ref.to_dict()
                monto = float(datos.get("monto", 0.0) or 0.0)
                rif = datos.get("rif", "---")
                cliente = datos.get("cliente", "---")
                campana_act = datos.get("campana_activa", False)

                st.success(f"Registro Encontrado: {serial_buscado}")
                col_d1, col_d2, col_d3 = st.columns(3)
                col_d1.write(f"**Cliente:** {cliente}")
                col_d2.write(f"**RIF:** {rif}")
                col_d3.write(f"**Monto Pendiente:** USD {monto:.2f}")

                if monto <= 0.0:
                    st.info("🟢 Estatus: SOLVENTE (Habilitado para recibir campañas)")
                    if campana_act:
                        st.caption(f"📢 Campaña activa asignada: **{datos.get('campana_titulo', '')}** — {datos.get('campana_mensaje', '')}")
                elif monto <= 120.0:
                    st.warning("⚠️ Estatus: CUOTA PENDIENTE (Campañas bloqueadas por deuda)")
                else:
                    st.error("🚨 Estatus: ATENCIÓN REQUERIDA (Campañas bloqueadas por mora grave)")
            else:
                st.info(f"🟢 El serial **{serial_buscado}** NO aparece en el reporte de deudas. El POS operará como **SOLVENTE** y recibirá cualquier campaña global activa.")

# ------------------------------------------------------------------------------
# PESTAÑA 3: CENTRO DE CAMPAÑAS (GLOBAL + EXCEL POR LOTES + SERIAL ÚNICO)
# ------------------------------------------------------------------------------
with tab_campanas:
    st.subheader("📢 Centro de Comunicados y Campañas de Mercadeo")
    st.info("💡 **Recuerda cómo opera el filtro automático:** Si un POS tiene deuda (`monto > 0`), ignorará cualquier campaña y mostrará su cobro. Si está solvente, mostrará la campaña **una sola vez**.")

    subtab_global, subtab_excel, subtab_individual = st.tabs([
        "🎄 1. Masiva Global (Sin Archivo)",
        "📁 2. Lote por Excel / CSV (Varios Seriales)",
        "🎯 3. Un Solo Serial"
    ])

    # MODALIDAD 1: GLOBAL PARA TODA LA FLOTA
    with subtab_global:
        st.markdown("##### Enviar a TODOS los POS solventes del país (No requiere subir seriales)")
        ref_global = db.collection("configuracion").document("anuncio_global")
        doc_global = ref_global.get()
        datos_global = doc_global.to_dict() if doc_global.exists else {}
        activo_actual = datos_global.get("activo", False)

        st.write(f"**Estatus actual del anuncio nacional:** {'🟢 ACTIVO EN CALLE' if activo_actual else '⚪ APAGADO'}")

        with st.form("form_global"):
            tit_g = st.text_input("Título de la Campaña", value=datos_global.get("titulo", "¡Feliz Navidad de parte de HayPunto! 🎄"))
            msg_g = st.text_area("Contenido del Mensaje", value=datos_global.get("mensaje", "Queremos desearle unas felices fiestas. Agradecemos su lealtad y compromiso. ¡Seguimos creciendo juntos!"))
            
            c1, c2 = st.columns(2)
            btn_act = c1.form_submit_button("🚀 Activar para Toda la Flota Solvente", use_container_width=True)
            btn_des = c2.form_submit_button("🛑 Apagar Anuncio Global", use_container_width=True)

        if btn_act:
            if tit_g and msg_g:
                ref_global.set({
                    "activo": True,
                    "titulo": tit_g,
                    "mensaje": msg_g,
                    "tipo": "GLOBAL",
                    "fecha_actualizacion": datetime.now()
                })
                st.success("✅ ¡Campaña global encendida! Todo POS solvente la recibirá una sola vez.")
                st.rerun()
            else:
                st.error("Por favor completa el título y mensaje.")

        if btn_des:
            ref_global.set({"activo": False}, merge=True)
            st.warning("⚠️ Campaña global apagada.")
            st.rerun()

   # MODALIDAD 2: LOTE ESPECÍFICO SUBIENDO ARCHIVO EXCEL O CSV
    with subtab_excel:
        st.markdown("##### Enviar Bienvenidas o Promos a una lista específica de Seriales")
        st.write("Descarga la plantilla oficial en Excel, llena tus seriales ordenadamente por columnas y vuelve a subirla aquí:")

        # 1. Creamos un archivo Excel (.xlsx) real en memoria con columnas separadas y emojis intactos
        df_plantilla = pd.DataFrame({
            "Serial": ["NDB300004370", "17326WL2689001"],
            "Titulo": ["¡Bienvenido a HayPunto! 🎉", "Aviso Especial ⭐"],
            "Mensaje": [
                "Estimado comercio, gracias por preferirnos. Revise su correo para ver su plan postventa.",
                "Queremos agradecerle por mantenerse al día con su servicio postventa."
            ]
        })

        buffer_excel = io.BytesIO()
        with pd.ExcelWriter(buffer_excel, engine="openpyxl") as writer:
            df_plantilla.to_excel(writer, index=False, sheet_name="Campanas")

        st.download_button(
            label="📥 Descargar Plantilla Ordenada en Excel (.xlsx)",
            data=buffer_excel.getvalue(),
            file_name="Plantilla_Campana_Seriales.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        # 2. Casilla para subir el archivo ya lleno
        archivo_lote = st.file_uploader("Arrastra aquí tu archivo Excel (.xlsx) con los seriales", type=["xlsx", "xls", "csv"])

        if archivo_lote is not None:
            try:
                if archivo_lote.name.endswith(".csv"):
                    # sep=None detecta automáticamente si el CSV viene con coma (,) o punto y coma (;)
                    df_lote = pd.read_csv(archivo_lote, sep=None, engine="python", encoding="utf-8-sig")
                else:
                    df_lote = pd.read_excel(archivo_lote)

                # Limpiamos espacios y estandarizamos nombres de columnas (ej. "Titulo" o "Título")
                df_lote.columns = [
                    c.strip().capitalize().replace("í", "i").replace("Í", "I")
                    for c in df_lote.columns
                ]
                
                st.write(f"✅ Vista previa ordenada ({len(df_lote)} equipos detectados):")
                st.dataframe(df_lote.head(5), use_container_width=True, hide_index=True)

                if st.button("📤 Programar Campaña para estos Seriales", use_container_width=True):
                    if "Serial" not in df_lote.columns or "Mensaje" not in df_lote.columns:
                        st.error("❌ El archivo debe contener las columnas 'Serial' y 'Mensaje'.")
                    else:
                        batch = db.batch()
                        cont_lote = 0
                        enviados = 0

                        with st.spinner("Sincronizando mensajes con Firebase..."):
                            for _, fila in df_lote.iterrows():
                                ser = str(fila.get("Serial", "")).strip().upper()
                                tit = str(fila.get("Titulo", "Comunicado HayPunto 🎉")).strip()
                                msg = str(fila.get("Mensaje", "")).strip()

                                if ser and ser != "NAN" and msg and msg != "NAN":
                                    ref_doc = db.collection("deudas").document(ser)
                                    # merge=True respeta la deuda existente si el comercio debe dinero
                                    batch.set(ref_doc, {
                                        "campana_activa": True,
                                        "campana_titulo": tit,
                                        "campana_mensaje": msg,
                                        "fecha_campana": datetime.now()
                                    }, merge=True)
                                    cont_lote += 1
                                    enviados += 1

                                    if cont_lote == 400:
                                        batch.commit()
                                        batch = db.batch()
                                        cont_lote = 0

                            if cont_lote > 0:
                                batch.commit()

                        st.success(f"🎉 ¡Listo! Se programó la campaña para **{enviados} terminales**. Los que estén solventes la recibirán una sola vez.")
            except Exception as e:
                st.error(f"Error procesando el archivo: {e}")

    # MODALIDAD 3: UN SOLO SERIAL RÁPIDO
    with subtab_individual:
        st.markdown("##### Enviar Mensaje Directo a 1 Solo Terminal")
        with st.form("form_individual"):
            serial_ind = st.text_input("Serial del POS (ej: NDB300004370)").strip().upper()
            tit_ind = st.text_input("Título", value="¡Bienvenido a HayPunto! 🎉")
            msg_ind = st.text_area("Mensaje Personalizado", value="Estimado comercio, bienvenido a nuestro servicio. Revise su correo registrado para conocer el detalle de su plan postventa.")
            btn_enviar_ind = st.form_submit_button("📲 Enviar Notificación al POS", use_container_width=True)

        if btn_enviar_ind:
            if serial_ind and msg_ind:
                doc_ind_ref = db.collection("deudas").document(serial_ind)
                doc_ind_ref.set({
                    "campana_activa": True,
                    "campana_titulo": tit_ind,
                    "campana_mensaje": msg_ind,
                    "campana_tipo": "INDIVIDUAL",
                    "fecha_campana": datetime.now()
                }, merge=True)
                st.success(f"✅ Campaña programada exitosamente para el serial **{serial_ind}**.")
            else:
                st.error("Debes completar el serial y el mensaje.")
