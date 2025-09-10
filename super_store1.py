import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import mysql.connector
from mysql.connector import Error
import warnings
warnings.filterwarnings('ignore')


class DatabaseManager:
    """Handles all database operations"""
    
    def __init__(self, config):
        self.config = config
    
    def connect(self):
        """Create database connection"""
        try:
            connection = mysql.connector.connect(**self.config)
            return connection
        except mysql.connector.Error as e:
            self._handle_connection_error(e)
            return None
    
    def _handle_connection_error(self, e):
        """Handle database connection errors"""
        error_code = e.errno
        if error_code == 1045:
            st.error("❌ Access denied: Wrong username or password!")
        elif error_code == 2003:
            st.error("❌ Can't connect to MySQL server. Is MySQL running on localhost:3306?")
        elif error_code == 1049:
            st.error("❌ Database 'superstore_db' doesn't exist!")
        else:
            st.error(f"❌ MySQL Error ({error_code}): {e}")
    
    @st.cache_data(ttl=300)
    def get_data(_self):
        """Fetch data from MySQL database"""
        connection = None
        try:
            connection = _self.connect()
            
            if not connection or not connection.is_connected():
                return pd.DataFrame()
            
            cursor = connection.cursor()
            
            # Check available tables
            cursor.execute("SHOW TABLES")
            tables = [table[0] for table in cursor.fetchall()]
            
            if 'superstore' not in tables:
                st.error("❌ Table 'superstore' not found!")
                return pd.DataFrame()
            
            # Get table structure
            cursor.execute("DESCRIBE superstore")
            columns_info = cursor.fetchall()
            column_names = [col[0] for col in columns_info]
            
            # Check required columns
            required_columns = ['Order_Date', 'Ship_Date', 'Sales']
            missing_columns = [col for col in required_columns if col not in column_names]
            if missing_columns:
                st.error(f"❌ Missing required columns: {missing_columns}")
                return pd.DataFrame()
            
            # Fetch data
            query = "SELECT * FROM superstore LIMIT 5000"
            cursor.execute(query)
            rows = cursor.fetchall()
            
            if not rows:
                st.warning("⚠️ Table exists but contains no data!")
                return pd.DataFrame()
            
            # Create DataFrame
            df = pd.DataFrame(rows, columns=column_names)
            
            # Data preprocessing
            df = _self._preprocess_data(df)
            
            return df
            
        except Exception as e:
            st.error(f"❌ Unexpected error: {str(e)}")
            return pd.DataFrame()
            
        finally:
            if connection and connection.is_connected():
                connection.close()
    
    def _preprocess_data(self, df):
        """Preprocess the data"""
        # Convert date columns
        date_columns = ['Order_Date', 'Ship_Date']
        for col in date_columns:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors='coerce')
        
        # Create derived columns
        df["Month_Year"] = df["Order_Date"].dt.to_period("M").astype(str)
        df["Shipping_Days"] = (df["Ship_Date"] - df["Order_Date"]).dt.days
        
        # Handle Profit column
        if 'Profit' in df.columns and 'Sales' in df.columns:
            df["Profit_Margin"] = np.where(df["Sales"] != 0, (df["Profit"] / df["Sales"]) * 100, 0)
        else:
            df["Profit_Margin"] = 0
            if 'Profit' not in df.columns:
                df["Profit"] = 0
        
        return df
    
    def execute_query(self, query):
        """Execute a custom SQL query"""
        connection = None
        try:
            connection = self.connect()
            
            if not connection:
                return pd.DataFrame()
            
            cursor = connection.cursor()
            cursor.execute(query)
            
            # Get column names
            column_names = [desc[0] for desc in cursor.description] if cursor.description else []
            rows = cursor.fetchall()
            
            if rows and column_names:
                return pd.DataFrame(rows, columns=column_names)
            else:
                return pd.DataFrame()
                
        except mysql.connector.Error as e:
            st.error(f"❌ MySQL Error: {str(e)}")
            return pd.DataFrame()
        except Exception as e:
            st.error(f"❌ Query execution failed: {str(e)}")
            return pd.DataFrame()
        finally:
            if connection and connection.is_connected():
                connection.close()


class DataAnalyzer:
    """Handles data analysis and visualization"""
    
    def __init__(self, df):
        self.df = df
    
    def get_basic_metrics(self):
        """Calculate basic metrics"""
        metrics = {}
        metrics['total_sales'] = self.df['Sales'].sum()
        metrics['total_profit'] = self.df['Profit'].sum() if 'Profit' in self.df.columns else 0
        
        if 'Order_ID' in self.df.columns:
            metrics['total_orders'] = self.df['Order_ID'].nunique()
            metrics['avg_order_value'] = self.df.groupby('Order_ID')['Sales'].sum().mean()
        else:
            metrics['total_orders'] = len(self.df)
            metrics['avg_order_value'] = self.df['Sales'].mean()
        
        return metrics
    
    def get_monthly_sales_trend(self):
        """Get monthly sales trend data"""
        return self.df.groupby("Month_Year")["Sales"].sum().reset_index()
    
    def get_category_sales(self):
        """Get sales by category"""
        if 'Category' in self.df.columns:
            return self.df.groupby("Category")["Sales"].sum().reset_index()
        return pd.DataFrame()
    
    def get_top_subcategories(self, n=10):
        """Get top N subcategories by sales"""
        if 'Sub_Category' in self.df.columns:
            return self.df.groupby("Sub_Category")["Sales"].sum().nlargest(n).reset_index()
        elif 'Product_Name' in self.df.columns:
            return self.df.groupby("Product_Name")["Sales"].sum().nlargest(n).reset_index()
        return pd.DataFrame()
    
    def calculate_rfm(self):
        """Calculate RFM analysis"""
        if not all(col in self.df.columns for col in ['Customer_ID', 'Order_Date', 'Sales']):
            return None
        
        snapshot_date = self.df["Order_Date"].max() + pd.Timedelta(days=1)
        order_col = 'Order_ID' if 'Order_ID' in self.df.columns else 'Customer_ID'
        
        rfm = self.df.groupby("Customer_ID").agg({
            "Order_Date": lambda x: (snapshot_date - x.max()).days,
            order_col: "nunique",
            "Sales": "sum"
        }).reset_index()
        rfm.columns = ["Customer_ID", "Recency", "Frequency", "Monetary"]
        
        # Calculate RFM scores
        rfm["R_Score"] = pd.qcut(rfm["Recency"], 4, labels=[4,3,2,1])
        rfm["F_Score"] = pd.qcut(rfm["Frequency"].rank(method="first"), 4, labels=[1,2,3,4])
        rfm["M_Score"] = pd.qcut(rfm["Monetary"], 4, labels=[1,2,3,4])
        
        rfm["RFM_Score"] = (rfm["R_Score"].astype(int) + 
                           rfm["F_Score"].astype(int) + 
                           rfm["M_Score"].astype(int))
        
        rfm["Segment"] = rfm["RFM_Score"].apply(self._segment_customers)
        
        return rfm
    
    def _segment_customers(self, score):
        """Segment customers based on RFM score"""
        if score >= 10:
            return "Champions"
        elif score >= 8:
            return "Loyal"
        elif score >= 6:
            return "Potential"
        else:
            return "At Risk"
    
    def detect_shipping_outliers(self):
        """Detect outliers in shipping days"""
        Q1 = self.df["Shipping_Days"].quantile(0.25)
        Q3 = self.df["Shipping_Days"].quantile(0.75)
        IQR = Q3 - Q1
        lower_bound = Q1 - 1.5 * IQR
        upper_bound = Q3 + 1.5 * IQR
        
        outliers = self.df[(self.df["Shipping_Days"] < lower_bound) | 
                          (self.df["Shipping_Days"] > upper_bound)]
        
        return outliers, upper_bound
    
    def get_seasonal_analysis(self):
        """Get seasonal sales analysis"""
        df_copy = self.df.copy()
        df_copy["Month"] = df_copy["Order_Date"].dt.month
        return df_copy.groupby("Month")["Sales"].mean().reset_index()
    
    def get_yearly_sales(self):
        """Get yearly sales data"""
        return self.df.groupby(self.df["Order_Date"].dt.year)["Sales"].sum().reset_index()


class ChartGenerator:
    """Handles chart generation"""
    
    @staticmethod
    def create_line_chart(data, x_col, y_col, title, xlabel, ylabel):
        """Create a line chart"""
        fig, ax = plt.subplots(figsize=(10, 6))
        ax.plot(range(len(data)), data[y_col], marker='o', linewidth=2, markersize=4)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        
        step = max(1, len(data) // 10)
        tick_positions = range(0, len(data), step)
        ax.set_xticks(tick_positions)
        ax.set_xticklabels([data.iloc[i][x_col] for i in tick_positions], rotation=45)
        
        plt.tight_layout()
        return fig
    
    @staticmethod
    def create_bar_chart(data, x_col, y_col, title, xlabel, ylabel, show_values=True):
        """Create a bar chart"""
        fig, ax = plt.subplots(figsize=(10, 6))
        bars = ax.bar(data[x_col], data[y_col])
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        
        if show_values:
            for bar in bars:
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width()/2., height,
                       f'${height:,.0f}', ha='center', va='bottom')
        
        plt.xticks(rotation=45)
        plt.tight_layout()
        return fig
    
    @staticmethod
    def create_horizontal_bar_chart(data, x_col, y_col, title, xlabel):
        """Create a horizontal bar chart"""
        fig, ax = plt.subplots(figsize=(12, 6))
        sns.barplot(data=data, x=x_col, y=y_col, ax=ax)
        ax.set_xlabel(xlabel)
        ax.set_title(title)
        plt.tight_layout()
        return fig
    
    @staticmethod
    def create_pie_chart(data, title):
        """Create a pie chart"""
        fig, ax = plt.subplots(figsize=(8, 6))
        wedges, texts, autotexts = ax.pie(data.values, labels=data.index, 
                                         autopct='%1.1f%%', startangle=90)
        ax.set_title(title)
        plt.tight_layout()
        return fig
    
    @staticmethod
    def create_histogram(data, column, title, xlabel, ylabel, bins=30):
        """Create a histogram"""
        fig, ax = plt.subplots(figsize=(8, 6))
        ax.hist(data[column], bins=bins, edgecolor='black', alpha=0.7)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        plt.tight_layout()
        return fig
    
    @staticmethod
    def create_boxplot(data, column, title, ylabel):
        """Create a boxplot"""
        fig, ax = plt.subplots(figsize=(8, 6))
        bp = ax.boxplot(data[column], patch_artist=True)
        bp['boxes'][0].set_facecolor('lightblue')
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, alpha=0.3)
        plt.tight_layout()
        return fig


class SuperstoreDashboard:
    """Main dashboard class"""
    
    def __init__(self):
        self.setup_page_config()
        self.db_manager = DatabaseManager({
            'host': '127.0.0.1',
            'user': 'root',
            'password': 'Amanade1705',
            'database': 'superstore_db',
            'port': 3306,
            'charset': 'utf8mb4',
            'autocommit': True
        })
        self.chart_generator = ChartGenerator()
        
        # Configure matplotlib style
        plt.style.use('seaborn-v0_8')
        sns.set_palette("husl")
    
    def setup_page_config(self):
        """Setup page configuration"""
        st.set_page_config(
            page_title="Superstore Analytics",
            page_icon="📊",
            layout="wide",
            initial_sidebar_state="expanded"
        )
        
        # Initialize session state
        if 'current_page' not in st.session_state:
            st.session_state.current_page = "📈 Sales Overview"
    
    def load_data(self):
        """Load and validate data"""
        df = self.db_manager.get_data()
        
        if df.empty:
            st.error("❌ Unable to load data from database. Please check your connection.")
            st.stop()
        
        return df
    
    def render_navigation(self):
        """Render navigation menu"""
        st.markdown("### 🧭 Navigation")
        pages = [
            ("📈", "Sales Overview"),
            ("👤", "Customer Segmentation (RFM)"),
            ("📅", "Forecasting"),
            ("🚨", "Outlier Detection"), 
            ("🗃️", "SQL Data View")
        ]
        
        cols = st.columns(len(pages))
        for i, (icon, name) in enumerate(pages):
            with cols[i]:
                full_name = f"{icon} {name}"
                if st.button(
                    full_name,
                    use_container_width=True,
                    type="primary" if st.session_state.current_page == full_name else "secondary"
                ):
                    st.session_state.current_page = full_name
        
        st.markdown("---")
    
    def render_sidebar(self, df, analyzer):
        """Render sidebar with data summary"""
        st.sidebar.header("📊 Data Summary")
        st.sidebar.write(f"**Records:** {len(df):,}")
        st.sidebar.write(f"**Date Range:** {df['Order_Date'].min().strftime('%Y-%m')} to {df['Order_Date'].max().strftime('%Y-%m')}")
        
        if 'Category' in df.columns:
            st.sidebar.write(f"**Categories:** {df['Category'].nunique()}")
        if 'Customer_ID' in df.columns:
            st.sidebar.write(f"**Customers:** {df['Customer_ID'].nunique():,}")
    
    def render_sales_overview(self, analyzer):
        """Render sales overview page"""
        st.header("📈 Sales Overview")
        
        # Display metrics
        metrics = analyzer.get_basic_metrics()
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Total Sales", f"${metrics['total_sales']:,.0f}")
        with col2:
            st.metric("Total Profit", f"${metrics['total_profit']:,.0f}")
        with col3:
            st.metric("Total Orders", f"{metrics['total_orders']:,}")
        with col4:
            st.metric("Avg Order Value", f"${metrics['avg_order_value']:.0f}")
        
        st.markdown("---")
        
        # Charts
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("Monthly Sales Trend")
            monthly_sales = analyzer.get_monthly_sales_trend()
            if not monthly_sales.empty:
                fig = self.chart_generator.create_line_chart(
                    monthly_sales, "Month_Year", "Sales",
                    "Monthly Sales Performance", "Month", "Sales ($)"
                )
                st.pyplot(fig)
        
        with col2:
            st.subheader("Sales by Category")
            category_sales = analyzer.get_category_sales()
            if not category_sales.empty:
                fig = self.chart_generator.create_bar_chart(
                    category_sales, "Category", "Sales",
                    "Total Sales by Category", "Category", "Sales ($)"
                )
                st.pyplot(fig)
            else:
                st.info("Category column not available in the dataset.")
        
        # Top subcategories
        top_subcategories = analyzer.get_top_subcategories()
        if not top_subcategories.empty:
            st.subheader("Top 10 Sub-Categories by Sales")
            y_col = "Sub_Category" if "Sub_Category" in top_subcategories.columns else "Product_Name"
            fig = self.chart_generator.create_horizontal_bar_chart(
                top_subcategories, "Sales", y_col,
                f"Top 10 {y_col.replace('_', ' ')}s by Sales", "Sales ($)"
            )
            st.pyplot(fig)
    
    def render_customer_segmentation(self, analyzer):
        """Render customer segmentation page"""
        st.header("👤 Customer Segmentation Analysis")
        
        rfm = analyzer.calculate_rfm()
        
        if rfm is None:
            st.error("❌ Cannot perform RFM analysis. Missing required columns: Customer_ID, Order_Date, and Sales.")
            return
        
        # Display metrics
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total Customers", len(rfm))
        with col2:
            st.metric("Champions", len(rfm[rfm["Segment"] == "Champions"]))
        with col3:
            st.metric("Avg Recency", f"{rfm['Recency'].mean():.0f} days")
        with col4:
            st.metric("Avg Frequency", f"{rfm['Frequency'].mean():.1f}")
        
        st.markdown("---")
        
        # Charts
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("Customer Segments Distribution")
            segment_counts = rfm["Segment"].value_counts()
            fig = self.chart_generator.create_pie_chart(segment_counts, "Customer Segments")
            st.pyplot(fig)
        
        with col2:
            st.subheader("RFM Score Distribution")
            fig = self.chart_generator.create_histogram(
                rfm, "RFM_Score", "Distribution of RFM Scores",
                "RFM Score", "Number of Customers", bins=10
            )
            st.pyplot(fig)
        
        # RFM Summary
        st.subheader("📋 RFM Summary by Segment")
        rfm_summary = rfm.groupby("Segment").agg({
            "Recency": "mean",
            "Frequency": "mean",
            "Monetary": "mean",
            "Customer_ID": "count"
        }).round(2).reset_index()
        rfm_summary.columns = ["Segment", "Avg Recency (days)", "Avg Frequency", "Avg Monetary ($)", "Count"]
        st.dataframe(rfm_summary, use_container_width=True)
    
    def render_forecasting(self, analyzer):
        """Render forecasting page"""
        st.header("📅 Sales Forecasting")
        
        # Prepare monthly data
        monthly_data = analyzer.df.set_index("Order_Date").resample("M")["Sales"].sum().reset_index()
        monthly_data["Month"] = monthly_data["Order_Date"].dt.to_period("M").astype(str)
        
        # Moving average
        window_size = st.slider("Moving Average Window (months)", 2, 12, 3)
        monthly_data["SMA"] = monthly_data["Sales"].rolling(window=window_size).mean()
        
        # Display metrics
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Latest Month Sales", f"${monthly_data['Sales'].iloc[-1]:,.0f}")
        with col2:
            latest_sma = monthly_data["SMA"].dropna().iloc[-1]
            st.metric("Latest SMA", f"${latest_sma:,.0f}")
        with col3:
            growth_rate = ((monthly_data["Sales"].iloc[-1] - monthly_data["Sales"].iloc[-2]) / monthly_data["Sales"].iloc[-2]) * 100
            st.metric("MoM Growth", f"{growth_rate:.1f}%")
        
        st.markdown("---")
        
        # Charts
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("Sales Trend with Moving Average")
            fig, ax = plt.subplots(figsize=(12, 6))
            ax.plot(range(len(monthly_data)), monthly_data["Sales"], 
                   marker='o', label='Actual Sales', linewidth=2)
            
            sma_data = monthly_data["SMA"].dropna()
            sma_start_idx = window_size - 1
            ax.plot(range(sma_start_idx, len(monthly_data)), sma_data, 
                   marker='s', label=f'SMA ({window_size})', linewidth=2, linestyle='--')
            
            ax.set_xlabel("Month")
            ax.set_ylabel("Sales ($)")
            ax.set_title("Monthly Sales with Simple Moving Average")
            ax.legend()
            
            step = max(1, len(monthly_data) // 10)
            tick_positions = range(0, len(monthly_data), step)
            ax.set_xticks(tick_positions)
            ax.set_xticklabels([monthly_data.iloc[i]["Month"] for i in tick_positions], rotation=45)
            
            plt.tight_layout()
            st.pyplot(fig)
        
        with col2:
            st.subheader("Seasonal Analysis")
            monthly_avg = analyzer.get_seasonal_analysis()
            fig = self.chart_generator.create_bar_chart(
                monthly_avg, "Month", "Sales",
                "Average Monthly Sales Pattern", "Month", "Average Sales ($)",
                show_values=False
            )
            # Update x-axis labels
            fig.axes[0].set_xticks(range(1, 13))
            fig.axes[0].set_xticklabels(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                                       'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'])
            st.pyplot(fig)
        
        # Annual sales
        st.subheader("Sales Trend Analysis")
        yearly_sales = analyzer.get_yearly_sales()
        yearly_sales.columns = ["Year", "Sales"]
        fig = self.chart_generator.create_bar_chart(
            yearly_sales, "Year", "Sales",
            "Annual Sales Performance", "Year", "Total Sales ($)"
        )
        st.pyplot(fig)
    
    def render_outlier_detection(self, analyzer):
        """Render outlier detection page"""
        st.header("🚨 Outlier Detection Analysis")
        
        outliers, upper_bound = analyzer.detect_shipping_outliers()
        
        # Display metrics
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total Orders", len(analyzer.df))
        with col2:
            st.metric("Outliers Found", len(outliers))
        with col3:
            st.metric("Outlier Rate", f"{(len(outliers)/len(analyzer.df))*100:.1f}%")
        with col4:
            st.metric("Max Shipping Days", f"{analyzer.df['Shipping_Days'].max()}")
        
        st.markdown("---")
        
        # Charts
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("Shipping Days Box Plot")
            fig = self.chart_generator.create_boxplot(
                analyzer.df, "Shipping_Days", "Shipping Days Distribution", "Shipping Days"
            )
            st.pyplot(fig)
        
        with col2:
            st.subheader("Shipping Days Histogram")
            fig = self.chart_generator.create_histogram(
                analyzer.df, "Shipping_Days", "Distribution of Shipping Days",
                "Shipping Days", "Frequency"
            )
            # Add upper bound line
            fig.axes[0].axvline(upper_bound, color='red', linestyle='--', 
                              label=f'Upper Bound ({upper_bound:.1f})')
            fig.axes[0].legend()
            st.pyplot(fig)
        
        # Outlier details
        if len(outliers) > 0:
            st.subheader("🚨 Shipping Outliers Details")
            available_cols = ['Order_ID', 'Customer_Name', 'Ship_Mode', 'Shipping_Days']
            display_cols = [col for col in available_cols if col in outliers.columns]
            if display_cols:
                st.dataframe(outliers[display_cols].head(20), use_container_width=True)
    
    def render_sql_view(self):
        """Render SQL query interface"""
        st.header("🗃️ SQL Query Interface")
        st.write("Execute custom SQL queries on the superstore database.")
        
        # Sample queries
        sample_queries = {
            "All Data (Limit 100)": "SELECT * FROM superstore LIMIT 100",
            "Sales by Region": "SELECT Region, SUM(Sales) as Total_Sales FROM superstore GROUP BY Region ORDER BY Total_Sales DESC",
            "Top 10 Customers": "SELECT Customer_Name, SUM(Sales) as Total_Sales FROM superstore GROUP BY Customer_Name ORDER BY Total_Sales DESC LIMIT 10",
            "Monthly Sales": "SELECT DATE_FORMAT(Order_Date, '%Y-%m') as Month, SUM(Sales) as Sales FROM superstore GROUP BY Month ORDER BY Month"
        }
        
        selected_sample = st.selectbox("Choose a sample query:", list(sample_queries.keys()))
        
        query = st.text_area(
            "SQL Query:",
            value=sample_queries[selected_sample],
            height=150,
            help="Write your SQL query here. Table name is 'superstore'."
        )
        
        if st.button("🚀 Execute Query"):
            if query.strip():
                with st.spinner("Executing query..."):
                    result = self.db_manager.execute_query(query)
                
                if len(result) > 0:
                    st.success(f"✅ Query executed successfully! Returned {len(result)} rows.")
                    st.subheader("Query Results")
                    st.dataframe(result, use_container_width=True)
                    
                    # Basic statistics
                    numeric_cols = result.select_dtypes(include=[np.number]).columns
                    if len(numeric_cols) > 0:
                        st.subheader("Numeric Summary")
                        st.dataframe(result[numeric_cols].describe(), use_container_width=True)
                else:
                    st.info("Query returned no results.")
            else:
                st.warning("Please enter a SQL query.")
    
    def run(self):
        """Main application runner"""
        # Main title
        st.title("📊 Superstore Analytics Dashboard")
        
        # Load data
        df = self.load_data()
        analyzer = DataAnalyzer(df)
        
        # Render navigation
        self.render_navigation()
        
        # Render sidebar
        self.render_sidebar(df, analyzer)
        
        # Get current page and render content
        page = st.session_state.current_page
        
        if page == "📈 Sales Overview":
            self.render_sales_overview(analyzer)
        elif page == "👤 Customer Segmentation (RFM)":
            self.render_customer_segmentation(analyzer)
        elif page == "📅 Forecasting":
            self.render_forecasting(analyzer)
        elif page == "🚨 Outlier Detection":
            self.render_outlier_detection(analyzer)
        elif page == "🗃️ SQL Data View":
            self.render_sql_view()
        
        # Footer
        st.markdown("---")
        st.markdown(
            """
            <div style='text-align: center; color: gray; padding: 20px;'>
                📊 <strong>Superstore Analytics Dashboard</strong><br>
                Built with Streamlit, MySQL, Pandas, NumPy, Matplotlib & Seaborn
            </div>
            """,
            unsafe_allow_html=True
        )


# Run the application
if __name__ == "__main__":
    dashboard = SuperstoreDashboard()
    dashboard.run()