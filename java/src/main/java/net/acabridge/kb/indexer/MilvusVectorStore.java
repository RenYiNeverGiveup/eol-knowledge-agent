package net.acabridge.kb.indexer;

import io.milvus.client.MilvusServiceClient;
import io.milvus.grpc.SearchResults;
import io.milvus.param.MilvusParam;
import io.milvus.param.R;
import io.milvus.param.RpcStatus;
import io.milvus.param.collection.GetCollectionInfoRequest;
import io.milvus.param.collection.LoadCollectionRequest;
import io.milvus.param.dml.InsertParam;
import io.milvus.param.dml.SearchParam;
import io.milvus.param.index.CreateIndexParam;
import io.milvus.grpc.DataType;
import io.milvus.grpc.SearchResultData;
import io.milvus.param.collection.FieldType;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Milvus 向量存储客户端
 *
 * <p>负责第二阶段召回：向量相似度检索（语义匹配）。
 *
 * <p>Collection 设计：
 * <ul>
 *   <li>collection_name：<code>kb_document_chunk</code></li>
 *   <li>字段：id（PK）/ docId（INT64）/ chunkText（VARCHAR）/ embedding（FLOAT_VECTOR[1024]）/ visibleDeptIds / securityLevel</li>
 *   <li>索引：HNSW（M=16, efConstruction=200）</li>
 * </ul>
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class MilvusVectorStore {

    private final MilvusServiceClient milvusClient;

    @Value("${kb.milvus.collection:kb_document_chunk}")
    private String collectionName;

    @Value("${kb.milvus.dim:1024}")
    private Integer embeddingDim;

    @PostConstruct
    public void init() {
        ensureCollection();
        loadCollection();
    }

    /**
     * 确保 Collection 存在（首次启动时自动建表）
     */
    public void ensureCollection() {
        try {
            // 检查 collection 是否存在
            R<Boolean> hasCollection = milvusClient.hasCollection(
                io.milvus.param.collection.HasCollectionRequest.builder()
                    .collectionName(collectionName)
                    .build()
            );
            if (hasCollection.getData() != null && hasCollection.getData()) {
                log.info("[MilvusVectorStore] Collection 已存在: {}", collectionName);
                return;
            }

            // 创建 collection schema
            List<FieldType> fields = new ArrayList<>();
            fields.add(FieldType.newBuilder()
                .withName("id")
                .withDataType(DataType.Int64)
                .withPrimaryKey(true)
                .withAutoId(true)
                .build());
            fields.add(FieldType.newBuilder()
                .withName("docId")
                .withDataType(DataType.Int64)
                .build());
            fields.add(FieldType.newBuilder()
                .withName("chunkText")
                .withDataType(DataType.VarChar)
                .withMaxLength(8192)
                .build());
            fields.add(FieldType.newBuilder()
                .withName("embedding")
                .withDataType(DataType.FloatVector)
                .withDimension(embeddingDim)
                .build());
            fields.add(FieldType.newBuilder()
                .withName("visibleDeptIds")
                .withDataType(DataType.Array)
                .withElementType(DataType.Int64)
                .build());
            fields.add(FieldType.newBuilder()
                .withName("securityLevel")
                .withDataType(DataType.VarChar)
                .withMaxLength(32)
                .build());

            milvusClient.createCollection(
                io.milvus.param.collection.CreateCollectionParam.newBuilder()
                    .withCollectionName(collectionName)
                    .withFieldTypes(fields)
                    .build()
            );

            // 建 HNSW 索引
            milvusClient.createIndex(CreateIndexParam.newBuilder()
                .withCollectionName(collectionName)
                .withFieldName("embedding")
                .withIndexType(CreateIndexParam.IndexType.HNSW)
                .withMetricType(CreateIndexParam.MetricType.COSINE)
                .withExtraParam("{\"M\":16,\"efConstruction\":200}")
                .build());

            log.info("[MilvusVectorStore] Collection 创建完成: {}", collectionName);
        } catch (Exception e) {
            log.error("[MilvusVectorStore] Collection 初始化失败", e);
        }
    }

    public void loadCollection() {
        try {
            milvusClient.loadCollection(LoadCollectionRequest.builder()
                .collectionName(collectionName)
                .build());
            log.info("[MilvusVectorStore] Collection 加载完成: {}", collectionName);
        } catch (Exception e) {
            log.error("[MilvusVectorStore] Collection 加载失败", e);
        }
    }

    /**
     * 写入文档向量
     *
     * @param docId       文档 ID
     * @param chunkText   文本内容
     * @param embedding   1024 维向量
     * @param permission  权限元数据
     */
    public void insert(Long docId, String chunkText, List<Float> embedding,
                       List<Long> visibleDeptIds, String securityLevel) {
        try {
            List<InsertParam.Field> fields = new ArrayList<>();
            fields.add(new InsertParam.Field("docId", List.of(docId)));
            fields.add(new InsertParam.Field("chunkText", List.of(chunkText)));
            fields.add(new InsertParam.Field("embedding", List.of(embedding)));
            fields.add(new InsertParam.Field("visibleDeptIds", List.of(visibleDeptIds)));
            fields.add(new InsertParam.Field("securityLevel", List.of(securityLevel)));

            milvusClient.insert(InsertParam.newBuilder()
                .withCollectionName(collectionName)
                .withFields(fields)
                .build());

            log.debug("[MilvusVectorStore] 插入成功 docId={}", docId);
        } catch (Exception e) {
            log.error("[MilvusVectorStore] 插入失败 docId={}", docId, e);
        }
    }

    /**
     * 向量相似度检索
     *
     * @param queryEmbedding 查询向量
     * @param topK           返回数量
     * @return 召回结果（含 docId / chunkText / 距离分）
     */
    public List<Map<String, Object>> search(List<Float> queryEmbedding, int topK) {
        try {
            SearchParam param = SearchParam.newBuilder()
                .withCollectionName(collectionName)
                .withVectorFieldName("embedding")
                .withVectors(List.of(queryEmbedding))
                .withTopK(topK)
                .withMetricType(SearchParam.MetricType.COSINE)
                .withOutFields(List.of("docId", "chunkText", "visibleDeptIds", "securityLevel"))
                .build();

            R<SearchResults> response = milvusClient.search(param);
            SearchResultData data = response.getData().getResults();

            List<Map<String, Object>> results = new ArrayList<>();
            for (int i = 0; i < data.getIdsCount(); i++) {
                Map<String, Object> doc = new HashMap<>();
                doc.put("id", data.getIds(i));
                doc.put("docId", data.getFieldsData(1).getScalars().getLongData().getData(i));
                doc.put("content", data.getFieldsData(2).getScalars().getStringData().getData(i));
                doc.put("score", 1 - data.getDistances(i)); // 距离转相似度
                doc.put("vectorRank", i + 1);
                results.add(doc);
            }
            log.debug("[MilvusVectorStore] 向量召回 {} 条", results.size());
            return results;
        } catch (Exception e) {
            log.error("[MilvusVectorStore] 向量检索失败", e);
            return List.of();
        }
    }
}