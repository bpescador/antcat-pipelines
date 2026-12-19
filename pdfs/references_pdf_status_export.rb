# frozen_string_literal: true
#
# references_pdf_status_export.rb -- every AntCat reference with what AntCat holds for it: a PDF file, only a
# link, or nothing; and how much the catalogue uses it. READ ONLY (plucks and counts; nothing is saved, and the
# reference text is read from its cache column or formatted in memory, never written back).
#
# Why (Brian, 7 Dec 2026): a list of the PDFs AntCat still needs, with the citation, the full reference and
# the link, so he can look for them; the most used references first.
#
# Run with run_readonly_export.sh; writes "$OUT_PREFIX"_references_pdf_status.tsv:
#   reference_id, key, year, type, nesting_reference_id, pdf (file | link | none), file_name, url,
#   described_names (protonyms whose authorship cites it), history_items, full_reference
#   pdf_effective (added 19 Dec 2026): as pdf, but a nested reference (a chapter, or "new species attributed to")
#   whose own record holds nothing takes its parent's state as via_parent_file / via_parent_link; the PDF of a
#   nested reference is its parent's. Every count of PDFs still needed must use this column (Brian, 19 Dec).

out = "#{ENV.fetch('OUT_PREFIX')}_references_pdf_status.tsv"
clean = ->(v) { v.to_s.tr("\t\r\n", '   ').squeeze(' ').strip }

docs = {}
parents = Reference.where.not(nesting_reference_id: nil).pluck(:id, :nesting_reference_id).to_h
ReferenceDocument.pluck(:reference_id, :file_file_name, :url).each { |rid, f, u| docs[rid] = [f, u] }
described = Citation.group(:reference_id).count
history = HistoryItem.where.not(reference_id: nil).group(:reference_id).count

rows = 0
File.open(out, 'w') do |f|
  f.puts %w[reference_id key year type nesting_reference_id pdf file_name url described_names history_items full_reference pdf_effective].join("\t")
  Reference.find_each do |r|
    file, url = docs[r.id]
    pdf = file.present? ? 'file' : (url.present? ? 'link' : 'none')
    effective = pdf
    if pdf == 'none' && r.nesting_reference_id
      seen = {}
      pid = r.nesting_reference_id
      while pid && !seen[pid]
        seen[pid] = true
        pf, pu = docs[pid]
        if pf.present? then effective = 'via_parent_file'; break
        elsif pu.present? then effective = 'via_parent_link'; break
        end
        pid = parents[pid]
      end
    end
    full = r.plain_text_cache.presence || References::Formatted::PlainText.new(r).call
    f.puts [r.id, r.key.plain_text_key_with_suffixed_year, r.year, r.type, r.nesting_reference_id, pdf, file, url,
            described[r.id].to_i, history[r.id].to_i, full, effective].map(&clean).join("\t")
    rows += 1
  end
end
puts "#{rows} references -> #{out}"
puts "pdf: #{docs.count { |_, (f, _)| f.present? }} with a file, #{docs.count { |_, (f, u)| f.blank? && u.present? }} link only"
